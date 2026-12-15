+++
title = "Using Gemini's Decisions API as a model router for my Hermes agent"
date = 2026-12-15
description = "Gemini's Decisions API charges $0.10 per million input tokens and nothing for output. I used it to route my Hermes agent between models and replayed 98 real messages through it. It was fast and usually right, but it changed the model on only 17, and my own guardrails overruled it on 14 more."
draft = false

[extra]
og_image_alt = "Routing diagram: Chat message to Decisions API ($0.000062 a call), branching into Simple (Hydrogen, low effort), Moderate (Hydrogen, medium effort), and Complex (Neon, high effort)"
+++

{{ diagram(path="content/writing/hermes-complexity-routing/overview.svg", caption="Each routed chat message gets one cheap classifier call. The answer, plus my floors, picks the model and how hard it thinks.") }}

Using one LLM to pick which LLM answers a message usually feels backwards: you add a network hop, pay for output tokens and have to parse the reply. Google's Gemini Decisions API changes the maths. It charges $0.10 per million input tokens and nothing for output, or $0.000062 per routing call for my agent, which runs on [Hermes Agent](https://hermes-agent.nousresearch.com/), an open-source agent framework from Nous Research.

It is built for classification alone: you send an input and a question with fixed choices, and it returns one choice plus a confidence score from 0 to 1. Hermes 1.0 can already point subagents and scheduled jobs at fixed models, but nothing looks at an incoming chat message and decides how hard it is. I wrote a small plugin to do that, sending easy turns to a lighter model or lower effort.

I replayed 98 of my recent messages through it. Each call took about half a second, and the router changed which model replied on only 17 of them. When my own guardrails overruled the classifier, the classifier was usually the one that was right.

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
      "instructions": "How complex is this chat message to answer?",
      "criteria": {
        "simple": "Quick lookups, status checks, greetings.",
        "moderate": "Summaries, explanations, routine follow-ups.",
        "complex": "Decisions, analysis, screenshots, multi-step work."
      }
    }
  }
}
```

The instructions and criteria above are shortened. The tier and confidence pick the model and effort shown in the first diagram. A "simple" answer below 0.65 confidence is treated as moderate.

The plugin also has a Claude mapping, but there it only changes effort. Switching Claude models mid-conversation throws away the prompt cache, so it stays on Sonnet 5.5. I have not measured what a model swap costs in cache on Gemini, so any saving there is before that cost.

Only my own words are sent. IDs, quoted text, code blocks and pastes are stripped so pasted content is less able to steer the classifier, and an image becomes a tag. The text still goes to another service, so it is a privacy trade-off. My floors can only raise the tier: a key turn regex (request types where I always want full reasoning), an attached image, or setting up a scheduled job. A 2.5 second timeout, an error or a missing key falls back to the regex classifier I used before, with no model swap.

## Cost and latency

My live log averaged 620 input tokens a call, so 10,000 messages cost 62 cents. The replay sent longer inputs and all 98 calls together still cost under a cent. Gemini 3.5 Flash-Lite charges three times the input rate, plus $2.50 per million output tokens.

<figure class="glance">
<h3>Classifier cost per 10,000 messages</h3>
<div class="bar-row"><span>Decisions API</span><div class="bar" style="width:33.3%"></div><b>$0.62</b></div>
<div class="bar-row"><span>Gemini 3.5 Flash-Lite</span><div class="bar soft" style="width:100%"></div><b>$1.86 + output</b></div>
<figcaption>Input price only, assuming the same 620-token prompt. The Decisions API has no output charge.</figcaption>
</figure>

There is a free tier, but Google uses free tier data to improve its products, so I use a paid key.

I timed each replayed call on a fresh HTTPS connection, like the plugin uses.

<figure class="glance">
<h3>Decisions API response time, 98 calls</h3>
<div class="bar-row"><span>Fastest</span><div class="bar soft" style="width:36.4%"></div><b>367 ms</b></div>
<div class="bar-row"><span>Median</span><div class="bar" style="width:54.5%"></div><b>550 ms</b></div>
<div class="bar-row"><span>95th percentile</span><div class="bar" style="width:65.1%"></div><b>657 ms</b></div>
<div class="bar-row"><span>Slowest</span><div class="bar soft" style="width:100%"></div><b>1,009 ms</b></div>
<figcaption>Measured from Sydney. None came close to the 2.5 second timeout.</figcaption>
</figure>

So the router adds about half a second before the main model starts, and hard turns pay it for no benefit. That is fine for a chat agent and a real cost for anything that needs to feel instant.

## The results

My live log only had 21 messages, so I replayed 98 real ones from the last three weeks through the same cleaning, criteria and floors. I left out context summaries and repeats.

<figure class="glance">
<h3>Where 98 messages would have gone</h3>
<div class="stack" role="img" aria-label="67 called complex, 14 raised by the key turn floor, 6 moderate or raised to moderate, 11 stayed simple"><span style="width:68.4%"></span><span style="width:14.3%"></span><span style="width:6.1%"></span><span style="width:11.2%"></span></div>
<ul class="legend"><li>67 called complex: Neon, high effort</li><li>14 called simple, raised by the key turn floor: Neon, high effort</li><li>6 moderate, or simple with low confidence: Hydrogen, medium effort</li><li>11 stayed simple: Hydrogen, low effort</li></ul>
</figure>

The API called 67 messages complex, 30 simple and 1 moderate. My key turn regex matched 39, and the API had called 14 of those simple. I read back the 12 of those 14 I could match. Every one was a one-line acknowledgement, a request for links, a quick question or a bit of banter. The API was right. My regex matches words, not intent, and it also reads the previous few messages, so a "you okay?" after a serious question gets treated as serious.

Of the 59 messages the regex did not match, the API stepped 17 down to Hydrogen. Average confidence was 0.83 and all 98 calls succeeded. The live log showed the same picture: 19 of 21 messages on Neon at high effort.

## What I took from it

The Decisions API did its job: about half a second a call, under a cent for the whole replay, and better calls on short messages than my rules. It changed the model on only 17 of 98. It called 67 complex, and my key turn floor overruled it on 14 more. On the 12 of those I checked, it was right.

What I am changing next:

- **Match intent, not words.** Narrow the key turn regex, and stop it inheriting a label from earlier messages.
- **Check the regex first.** When it fires, skip the API call and save the half second.
- **Fix the middle tier.** Moderate came up once in 119 live and replayed calls, so my criteria need rewording.

If you put a classifier in front of your models, measure how often your own guardrails overrule it. For me that number said more than the classifier did.
