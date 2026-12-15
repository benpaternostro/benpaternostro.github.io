+++
title = "Using Gemini's Decisions API as a model router"
date = 2026-12-15
description = "Gemini's Decisions API charges $0.10 per million input tokens and nothing for output. I used it to route my Hermes agent between models and replayed 98 real messages through it. It answered in about half a second and was usually right, but my own guardrails meant it changed the model on only 17."
draft = true
+++

{{ diagram(path="content/writing/hermes-complexity-routing/overview.svg", caption="Each routed chat message gets one cheap classifier call. The answer, plus my floors, picks the model and how hard it thinks.") }}

Using one LLM to pick which LLM answers a message usually feels backwards: you add a network hop, pay for output tokens and have to constrain or parse the reply. Google's Gemini Decisions API changes the maths. It charges $0.10 per million input tokens and nothing for output, putting each routing call for my [Hermes](https://hermes-agent.nousresearch.com/) agent at $0.000062 on average.

At that price, classifying every chat message is practically free. I wrote a small Hermes plugin to see whether a decisions API works as a per-message router, sending easy turns to a lighter model or lower thinking effort while keeping the strongest model for hard ones.

I replayed 98 of my recent messages through it. Each call took about half a second, and the router changed which model replied on only 17 of them. When my own guardrails overruled the classifier, the classifier was usually the one that was right.

## Why a decisions API

Leaving an agent pinned to the strongest model at high effort works, but a quick lookup like "did that job finish?" does not need heavy reasoning. A decisions API suits routing because it is built for classification alone: you send an input and a question with fixed choices, and it returns one of those choices plus a confidence score between 0 and 1. No generated text, no output charge.

Hermes 1.0 can already point subagents, scheduled jobs and side tasks at different models, but those mappings are static per task. Nothing built in looks at an incoming chat message and decides how hard it is, so that is what the plugin handles.

## How it works

{{ diagram(path="content/writing/hermes-complexity-routing/detail.svg", caption="The full path, including the guardrails and the regex fallback.") }}

Scheduled jobs, subagents and messages where I ask for a specific effort level skip the router. Every other chat message makes one call to `gemini-decision-1` with a single question: is this simple, moderate or complex?

```json
{
  "model": "gemini-decision-1",
  "input": "User message:\nwhen does the next scheduled job run?",
  "questions": {
    "tier": {
      "type": "choice",
      "instructions": "Classify the complexity of answering this chat message sent to an assistant.",
      "criteria": {
        "simple": "Quick factual lookups or casual chat: dates, schedules, status checks, greetings or short acknowledgements.",
        "moderate": "Summaries, general discussion, explaining how something works or routine follow-up questions.",
        "complex": "Decisions, analysis, reviewing screenshots or multi-step reasoning and troubleshooting."
      }
    }
  }
}
```

The criteria above are shortened. Hermes can run on either Gemini or Claude, so the plugin has a mapping for each. The API returns a tier and a confidence score, which map to the model and thinking effort:

| Tier | Gemini | Claude |
| --- | --- | --- |
| Simple, confidence 0.65 or more | Gemini 4 Hydrogen, low effort | Sonnet 5.5, low effort |
| Moderate, or simple under 0.65 | Gemini 4 Hydrogen, medium effort | Sonnet 5.5, medium effort |
| Complex | Gemini 4 Neon, high effort | Sonnet 5.5, high effort |

On Claude it only changes the effort. Switching Claude models mid-conversation throws away the prompt cache, so it stays on Sonnet. I have not measured what a model swap costs in cache on Gemini, so any saving there is before that cost.

Four guardrails sit around the call:

- **Cleaned input.** Only my own words are sent. IDs, quoted text, code blocks and pasted articles are stripped so pasted content is less able to steer the classifier. Images are never sent, only a tag saying one is attached.
- **Floors.** The API picks the tier; my floors can only raise it. A regex catches key turns (request types where I always want full reasoning, which turned out to be most of what I send) even if the API says simple. Attached images and setting up a scheduled job also raise the tier, and a "simple" answer below 0.65 confidence becomes moderate.
- **Allowlist.** Before running a routed reply, the plugin checks that the chosen model and effort are on its allowlist.
- **Fallbacks.** A 2.5 second timeout, an HTTP error, a bad reply or a missing key all fall back to the regex classifier I used before, with no model swap. If the account runs out of credit, the plugin backs off for five minutes before trying again.

## Cost

Across the 21 calls in my live log, each request averaged 620 input tokens, with the largest at 1,213. At $0.10 per million input tokens and no output charge, an average call costs $0.000062, or 62 cents per 10,000 messages. The replay below sent longer inputs, averaging 807 tokens with the largest at 2,669, and all 98 calls together cost under a cent.

For comparison, Gemini 3.5 Flash-Lite costs $0.30 per million input tokens and $2.50 per million output, three times the input rate, and you still pay for output tokens and have to set up a schema or parse the reply.

<figure class="glance">
<h3>Classifier cost per 10,000 messages</h3>
<div class="bar-row"><span>Decisions API</span><div class="bar" style="width:33.3%"></div><b>$0.62</b></div>
<div class="bar-row"><span>Gemini 3.5 Flash-Lite</span><div class="bar soft" style="width:100%"></div><b>$1.86 + output</b></div>
<figcaption>Input price only, assuming the same 620-token prompt. The Decisions API has no output charge.</figcaption>
</figure>

The Decisions API also has a free tier, but Google uses free tier data to improve its products, so I use a paid key.

## Latency

My plugin does not log how long each call takes, so I measured it separately. I replayed 98 of my recent messages through the API from Sydney, each on a fresh HTTPS connection like the plugin uses.

<figure class="glance">
<h3>Decisions API response time, 98 calls</h3>
<div class="bar-row"><span>Fastest</span><div class="bar soft" style="width:36.4%"></div><b>367 ms</b></div>
<div class="bar-row"><span>Median</span><div class="bar" style="width:54.5%"></div><b>550 ms</b></div>
<div class="bar-row"><span>95th percentile</span><div class="bar" style="width:65.1%"></div><b>657 ms</b></div>
<div class="bar-row"><span>Slowest</span><div class="bar soft" style="width:100%"></div><b>1,009 ms</b></div>
<figcaption>Measured from Sydney. None came close to the 2.5 second timeout.</figcaption>
</figure>

So the router adds about half a second before the main model starts. Easy turns only feel faster if the lighter model or lower effort wins back more than that half second. Hard turns pay it for no benefit at all. For a chat agent that is acceptable. For anything that needs to feel instant, it is a real cost.

## Pros

- **Practically free.** At $0.000062 a call, the classifier costs far less than the model turns it chooses between.
- **Fixed choices.** The API returns one of my defined options directly, with no schema or parsing on my side.
- **Confidence scores.** A 0 to 1 score lets me set a 0.65 cutoff and treat a shaky "simple" as moderate.
- **Plain-English rules.** Tuning the classifier means editing a sentence in the criteria, not retraining a model.

## Cons

- **Another dependency.** Every routed turn relies on a second API being up, so fallback logic is mandatory.
- **About half a second per turn.** Every routed message waits on the extra call, including hard turns that end up on the strongest model anyway.
- **My guardrails override it.** My key turn regex matched 39 of the 98 replayed messages, so on those the API's answer could not change the model. Checking for key turns before the call would skip it on those and save the half second.
- **Extra data boundary.** Message text goes to another service. Stripping IDs, quotes and pastes helps, but it is still a privacy trade-off.
- **Limited value on Claude.** Swapping Claude models breaks the prompt cache, so routing can only adjust thinking effort there.

## The results

The live log only had 21 messages over two days, so I replayed 98 real messages from the last three weeks through the same cleaning, criteria and floors. I left out the context summaries Hermes stores as messages, and messages I had sent twice.

<figure class="glance">
<h3>Where 98 messages would have gone</h3>
<div class="stack" role="img" aria-label="67 called complex, 14 raised by the key turn floor, 6 moderate or raised to moderate, 11 stayed simple"><span style="width:68.4%"></span><span style="width:14.3%"></span><span style="width:6.1%"></span><span style="width:11.2%"></span></div>
<ul class="legend"><li>67 called complex: Neon, high effort</li><li>14 called simple, raised by the key turn floor: Neon, high effort</li><li>6 moderate, or simple with low confidence: Hydrogen, medium effort</li><li>11 stayed simple: Hydrogen, low effort</li></ul>
</figure>

The API called 67 messages complex, 30 simple and 1 moderate. The key turn regex matched 39 messages, and the API had called 14 of those simple. I read the ones I could match back. Every one was a one-line acknowledgement, a balance check, a request for links, a quick question about someone, or a bit of banter. Most were follow-ups. The API was right. My regex matches words, not intent, and it also reads the previous few messages, so a "you okay?" after a serious question gets treated as serious.

Of the 59 messages the regex did not match, the API stepped 17 down to Hydrogen. That is the router working as intended. Average confidence was 0.83, all 98 calls succeeded, and all used the Gemini mapping. The live log showed the same picture: 19 of 21 messages on Neon at high effort.

## What I took from it

The Decisions API did its job. It answered in about half a second, cost under a cent for the whole replay, and its calls on short messages were better than my rules. The router changed the model on only 17 of 98 messages because I built my guardrails to be safe, and they ended up overruling it on the turns where it was right.

What I am changing next:

- **Match intent, not words.** Narrow the key turn regex, and stop it inheriting a label from earlier messages.
- **Check the regex first.** When it fires, skip the API call and save the half second.
- **Fix the middle tier.** Moderate came up once in 119 calls, so my criteria need rewording.

If you put a classifier in front of your models, measure how often your own guardrails overrule it. For me that number said more than the classifier did.
