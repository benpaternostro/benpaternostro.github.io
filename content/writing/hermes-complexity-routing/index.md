+++
title = "Using Gemini's Decisions API as a model router"
date = 2026-12-15
description = "Gemini's Decisions API charges $0.10 per million input tokens and nothing for output. I used it as a per-message model router for my Hermes agent and replayed 91 messages through it: about half a second per call, and 83 of the 91 would still have gone to the strongest model."
draft = true
+++

{{ diagram(path="content/writing/hermes-complexity-routing/overview.svg", caption="Each routed chat message gets one cheap classifier call. The answer, plus my floors, picks the model and how hard it thinks.") }}

Using one LLM to pick which LLM answers a message usually feels backwards: you add a network hop, pay for output tokens and have to constrain or parse the reply. Google's Gemini Decisions API changes the maths. It charges $0.10 per million input tokens and nothing for output, putting each routing call for my [Hermes](https://hermes-agent.nousresearch.com/) agent at $0.000062 on average.

At that price, classifying every chat message is practically free. I wrote a small Hermes plugin to see whether a decisions API works as a per-message router, sending easy turns to a lighter model or lower thinking effort while keeping the strongest model for hard ones.

I replayed 91 of my recent messages through it. Each call took about half a second, and 83 of the 91 would still have gone to the strongest model. The classifier cost is negligible. Whether routing pays off depends on how many easy messages an agent gets.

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

Across the 21 calls in my live log, each request averaged 620 input tokens, with the largest at 1,213. At $0.10 per million input tokens and no output charge, an average call costs $0.000062, or 62 cents per 10,000 messages. The replay below sent longer inputs, averaging 1,034 tokens with the largest at 2,662, and all 91 calls together cost under a cent.

For comparison, Gemini 3.5 Flash-Lite costs $0.30 per million input tokens and $2.50 per million output, three times the input rate, and you still pay for output tokens and have to set up a schema or parse the reply.

<figure class="glance">
<h3>Classifier cost per 10,000 messages</h3>
<div class="bar-row"><span>Decisions API</span><div class="bar" style="width:33.3%"></div><b>$0.62</b></div>
<div class="bar-row"><span>Gemini 3.5 Flash-Lite</span><div class="bar soft" style="width:100%"></div><b>$1.86 + output</b></div>
<figcaption>Input price only, assuming the same 620-token prompt. The Decisions API has no output charge.</figcaption>
</figure>

The Decisions API also has a free tier, but Google uses free tier data to improve its products, so I use a paid key.

## Latency

My plugin does not log how long each call takes, so I measured it separately. I replayed 91 of my recent messages through the API from Sydney, each on a fresh HTTPS connection like the plugin uses.

<figure class="glance">
<h3>Decisions API response time, 91 calls</h3>
<div class="bar-row"><span>Fastest</span><div class="bar soft" style="width:36%"></div><b>350 ms</b></div>
<div class="bar-row"><span>Median</span><div class="bar" style="width:56.7%"></div><b>552 ms</b></div>
<div class="bar-row"><span>95th percentile</span><div class="bar" style="width:64.9%"></div><b>631 ms</b></div>
<div class="bar-row"><span>Slowest</span><div class="bar soft" style="width:100%"></div><b>973 ms</b></div>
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
- **Floors decide most turns.** My key turn regex matched 62 of the 91 replayed messages, so on about two thirds of them the API's answer could not change the model. Checking for key turns before the call would skip it on those and save the half second.
- **Extra data boundary.** Message text goes to another service. Stripping IDs, quotes and pastes helps, but it is still a privacy trade-off.
- **Limited value on Claude.** Swapping Claude models breaks the prompt cache, so routing can only adjust thinking effort there.

## The results

The live log only had 21 messages over two days, so I replayed 91 messages from the previous two and a half weeks through the same cleaning, criteria and floors.

<figure class="glance">
<h3>Where 91 messages would have run</h3>
<div class="stack" role="img" aria-label="58 called complex, 25 raised by the key turn floor, 1 raised by the confidence floor, 7 stayed simple"><span style="width:63.7%"></span><span style="width:27.5%"></span><span style="width:1.1%"></span><span style="width:7.7%"></span></div>
<ul class="legend"><li>58 called complex: Neon, high effort</li><li>25 called simple, raised by the key turn floor: Neon, high effort</li><li>1 called simple, raised by the confidence floor: Hydrogen, medium effort</li><li>7 stayed simple: Hydrogen, low effort</li></ul>
</figure>

The API called 58 messages complex, 33 simple and none moderate. It has not picked moderate once in 112 calls, live or replayed. The key turn floor raised 25 of the 33 simple ones. In total the regex tagged 62 of the 91 messages as key turns, and the API called 25 of those simple, with confidence from 0.45 to 0.99. I have not checked those 25 by hand, so I cannot say which side was right. Of the 29 messages the regex did not tag, the API stepped 8 down to Hydrogen. Average confidence was 0.78 and the lowest was 0.43. All 91 calls succeeded, and all used the Gemini mapping. That leaves 83 of 91 messages on Neon at high effort and 8 stepped down, so the router had little to save.

The live log over two days showed the same pattern: 19 of 21 messages on Neon at high effort. Most of what I send this agent is either called complex or matched by my key turn regex, so the router had a say on only 29 of 91 messages. An agent with fewer fixed rules or more quick lookups would save more, and the never-used moderate tier tells me my criteria need work. At about a hundredth of a cent a call, it is cheap enough to leave running while I tune them.
