+++
title = "Using Gemini's Decisions API as a model router"
date = 2026-12-15
description = "Gemini's Decisions API charges $0.10 per million input tokens and nothing for output. I built a Hermes plugin to test it as a per-message model router: design, cost, timing and trade-offs."
draft = true
+++

Using one LLM to pick which LLM answers a message usually feels backwards: you add a network hop, pay for output tokens and have to parse free text. Google's Gemini Decisions API changes the maths. It charges $0.10 per million input tokens and nothing for output, putting each routing call for my [Hermes](https://hermes-agent.nousresearch.com/) agent at $0.000062 on average.

At that price, classifying every chat message is practically free. I wrote a small Hermes plugin to see whether a decisions API works as a per-message router, sending easy turns to a lighter model or lower thinking effort while keeping the strongest model for hard ones.

## Why a decisions API

Leaving an agent pinned to the strongest model at high effort works, but a quick lookup like "did that job finish?" does not need heavy reasoning. A decisions API avoids the usual mess of LLM routing because it is built for classification alone: you send an input and a question with fixed choices, and it returns one of those choices plus a confidence score between 0 and 1. No generated text, no output charge.

Hermes 1.0 can already point subagents, scheduled jobs and side tasks at different models, but those mappings are static per task. Nothing built in looks at an incoming chat message and decides how hard it is, so that is what the plugin handles.

## How it works

[![Flow diagram: a chat message is cleaned, sent to the Gemini Decisions API, then floors and an allowlist are applied before the reply runs. Errors fall back to a regex classifier.](routing-flow.png)](routing-flow.png)

Scheduled jobs, subagents and messages where I ask for a specific effort level skip the router. Every other chat message makes one call to `gemini-decision-1` with a single question: is this simple, moderate or complex?

```json
{
  "model": "gemini-decision-1",
  "input": "User message:\nwhen does the next scheduled job run?",
  "questions": {
    "tier": {
      "type": "choice",
      "instructions": "Classify the complexity of answering this Discord message sent to an assistant.",
      "criteria": {
        "simple": "Quick factual lookups or casual chat: dates, schedules, status checks, greetings or short acknowledgements.",
        "moderate": "Summaries, general discussion, explaining how something works or routine follow-up questions.",
        "complex": "Decisions, analysis, reviewing screenshots or multi-step reasoning and troubleshooting."
      }
    }
  }
}
```

The criteria above are shortened. The API returns a tier and a confidence score, which map to the model and thinking effort:

| Tier | Gemini | Claude |
| --- | --- | --- |
| Simple, confidence 0.65 or more | Gemini 4 Hydrogen, low effort | Sonnet 5.5, low effort |
| Moderate, or simple under 0.65 | Gemini 4 Hydrogen, medium effort | Sonnet 5.5, medium effort |
| Complex | Gemini 4 Neon, high effort | Sonnet 5.5, high effort |

On Claude it only changes the effort. Switching Claude models mid-conversation throws away the prompt cache, so it stays on Sonnet.

Four guardrails sit around the call:

- **Cleaned input.** Only my own words are sent. IDs, quoted text, code blocks and pasted articles are stripped so pasted content cannot steer the classifier. Images are never sent, only a tag saying one is attached.
- **Floors.** The API picks the tier; my floors can only raise it. A regex catches key turns (messages that need full reasoning) even if the API says simple. Attached images, job setup and confidence below 0.65 also bump the tier up.
- **Allowlist.** Before running the reply, the plugin checks that the chosen model and effort are on its allowlist.
- **Fallbacks.** A 2.5 second timeout, an HTTP error, a bad reply or a missing key all fall back to the regex classifier I used before, with no model swap. If the account runs out of credit, the plugin backs off for five minutes before trying again.

## Cost

Across my logged calls, each request averaged 620 input tokens, with the largest at 1,213. At $0.10 per million input tokens and no output charge, an average call costs $0.000062, or 62 cents per 10,000 messages.

For comparison, Gemini 3.5 Flash-Lite costs $0.30 per million input tokens and $2.50 per million output, three times the input rate before you even pay for output tokens and parse the reply. The Decisions API also has a free tier, but Google uses free tier data to improve its products, so I use a paid key.

## Timing

Latency is the piece I have not measured yet. My plugin does not record how long each classification call takes, only whether it finished inside the 2.5 second timeout. Google describes the API as low latency, but it is still an extra serial network call before the main model starts generating.

That creates an asymmetric trade-off. Easy turns only feel faster if the lighter model or lower effort wins back more time than the router adds. Hard turns pay the routing hop for no benefit at all, and a stalled request can add up to 2.5 seconds before the regex fallback kicks in. For a chat agent that is probably acceptable, though anything that needs to feel instant should measure this first.

## Pros

- **Practically free.** At $0.000062 a call, the classifier costs far less than the model turns it chooses between.
- **Fixed choices.** The API returns one of my defined options directly, with no free-text parsing.
- **Confidence scores.** A 0 to 1 score lets me set a 0.65 cutoff and treat a shaky "simple" as moderate.
- **Plain-English rules.** Tuning the classifier means editing a sentence in the criteria, not retraining a model.

## Cons

- **Another dependency.** Every routed turn relies on a second API being up, so fallback logic is mandatory.
- **Serial latency.** Every routed message waits on an extra network call, including hard turns that end up on the strongest model anyway.
- **Weak on short hard prompts.** It underrates brief messages that still need careful thought, which is why the floors exist.
- **Extra data boundary.** Message text goes to another service. Stripping IDs, quotes and pastes helps, but it is still a privacy trade-off.
- **Limited value on Claude.** Swapping Claude models breaks the prompt cache, so routing can only adjust thinking effort there.

## The results so far

The early numbers are underwhelming, mostly because the sample is tiny: 21 messages over two days.

| API said | Floor | Ran on | Messages |
| --- | --- | --- | --- |
| Complex | None | Neon, high | 13 |
| Simple | Key turn | Neon, high | 6 |
| Simple | Confidence | Hydrogen, medium | 1 |
| Simple | None | Hydrogen, low | 1 |

The API called 8 messages simple, and the key turn floor caught 6 of them. Average confidence was 0.79, the lowest was 0.46, and the log showed no fallbacks. That left 19 of 21 messages on Neon at high effort and only 2 stepped down, so the router saved very little.

With 21 messages there is not enough data to judge the router properly, though the split already shows the real constraint. Most of what I sent in those two days genuinely needed the strong model, and a router cannot save much if easy turns are rare. An agent handling more quick lookups would get a bigger payoff. At $0.000062 a call, it is cheap enough to leave running and revisit once there is more data.
