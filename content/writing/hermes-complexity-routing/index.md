+++
title = "Routing Hermes messages by complexity"
date = 2026-12-15
description = "Using Google's Gemini Decisions API to pick the model and thinking effort for each Hermes Discord message, with floors to keep key turns on the strongest model."
draft = true
+++

I talk to a [Hermes](https://hermes-agent.nousresearch.com/) agent on Discord. Some messages are quick lookups, like "did that job finish?". Others need multi-step reasoning. Sending everything to the strongest model at high effort works, but it is slow and wasteful on easy turns.

I wrote a small plugin that uses Google's Gemini Decisions API to pick the model and thinking effort for each message: a fast, cheap model for quick lookups, and the strongest one for anything that matters.

## Why a plugin

As of Hermes 1.0, you can point subagents, scheduled jobs and side tasks like titles or vision at different models. That choice is set ahead of time for each kind of task. Nothing built in reads an incoming chat message and decides how hard it is.

## How a message is routed

[![Flow diagram: a chat message is cleaned, sent to the Gemini Decisions API, then floors and an allowlist are applied before the reply runs. Errors fall back to a regex classifier.](routing-flow.png)](routing-flow.png)

Each routed message is cleaned, classified, checked against a set of floors and verified against an allowlist before the reply runs.

Some turns skip routing completely: scheduled jobs, subagents and any message where I ask for an effort level myself ("quick answer", "use maximum reasoning").

Before this plugin, I used a regex classifier to set thinking effort. That regex is still in use: it drives one of the floors and acts as the fallback if the API fails.

## The classifier call

Each routed message makes one call to Google's Gemini Decisions API (`gemini-decision-1`) with a single question: is this simple, moderate or complex? The API answers with one of the three tiers and a confidence between 0 and 1.

The call gets cleaned text from the turn rather than the raw message, so pasted content cannot steer the classifier:

- Only my own words from the current message. Discord IDs, context headers, code blocks and quoted text are stripped.
- A pasted article or post is replaced with a marker saying one was pasted.
- A short tag when an image is attached. The image itself is never sent.
- The previous message, only when the new one is a short follow-up.

The request looks like this, with shortened criteria:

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

The call has a 2.5 second timeout. Any answer outside the three tiers, or a confidence that is not a number between 0 and 1, counts as a bad reply and falls back to the regex classifier.

## What each tier gets

| Tier | Examples | Gemini | Claude |
| --- | --- | --- | --- |
| Simple, confidence 0.65 or more | Schedules, status checks, quick lookups, "thanks" | Gemini 4 Hydrogen, low effort | Sonnet 5.5, low effort |
| Moderate, or simple under 0.65 | Summaries, how something works | Gemini 4 Hydrogen, medium effort | Sonnet 5.5, medium effort |
| Complex | Decisions, analysis, screenshots, multi-step work | Gemini 4 Neon, high effort | Sonnet 5.5, high effort |

On Gemini, the tier sets both the model and the effort. On Claude, it only sets the effort: switching Claude models mid-conversation throws away the prompt cache, so it stays on Sonnet. Before a routed turn runs, the chosen model and effort are checked against an allowlist.

## Floors

After the API answers, four floors can raise the tier but never lower it:

| Floor | When | Result |
| --- | --- | --- |
| Key turn | The regex matches a decision or review that needs full reasoning, even if the API said simple or moderate | Raised to complex: Neon, high |
| Image | A screenshot is attached | At least Neon, medium; high if complex |
| Setup | The API said simple, but the message sets up a job | Raised to moderate |
| Confidence | The API said simple with confidence under 0.65 | Raised to moderate |

## Fallbacks

If anything goes wrong, the router falls back to the regex classifier with no model swap. That covers a timeout, an HTTP error, a bad reply, no API key or an empty cleaned message. If the API says the account is out of credit, the router waits five minutes before trying again.

## First two days

This is a small sample: 21 classified messages over two days.

| API said | Floor | Ran on | Messages |
| --- | --- | --- | --- |
| Complex | None | Neon, high | 13 |
| Simple | Key turn | Neon, high | 6 |
| Simple | Confidence | Hydrogen, medium | 1 |
| Simple | None | Hydrogen, low | 1 |

- Each classifier call used about 620 input tokens on average (the largest was 1,213).
- Average confidence was 0.79, and the lowest was 0.46.
- The log showed no fallbacks to regex.

The API called 8 of the 21 messages simple, and the key turn floor caught 6 of them. The classifier tends to underrate short questions that still need careful thought, so the floor is doing real work. Most messages still end up on the strongest model, which is the right way to be wrong.
