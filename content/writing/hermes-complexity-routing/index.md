+++
title = "Routing my Hermes agent to different models by how hard the message is"
date = 2026-12-15
description = "How I used Google's Gemini Decisions API to send each message to my Hermes agent to the right model and thinking effort, with floors so important turns never get a weaker answer."
draft = true
+++

I run a [Hermes](https://hermes-agent.nousresearch.com/) agent that I talk to on Discord. Some messages are quick lookups, like "what time does it start?". Others need real reasoning over several steps. Sending everything to the strongest model at high effort works, but it is slow and wasteful for the easy ones.

So I wanted each message to go to the right model at the right effort: quick lookups to a fast, cheap model, and anything that matters to the strongest one.

## Doesn't Hermes do this already?

Not quite. As of Hermes 1.0, you can point subagents, scheduled jobs and side tasks like titles or vision at different models. That choice is set ahead of time for each kind of task. There is nothing built in that reads an incoming chat message and decides how hard it is, so I wrote a small plugin for that.

## How a message is routed

[![Flow diagram: a chat message is cleaned, sent to the Gemini Decisions API, then floors and an allowlist are applied before the reply runs. Errors fall back to a regex classifier.](routing-flow.png)](routing-flow.png)

Every chat message is cleaned, classified, floored and checked before the model is set. If the classifier fails, the regex classifier I used before sets the effort and the model stays as it was.

Some turns skip routing completely: scheduled jobs, subagents, and any message where I ask for an effort level myself ("quick answer", "use maximum reasoning").

## The classifier call

Each message makes one call to Google's Gemini Decisions API (`gemini-decision-1`) with a single question: is this simple, moderate or complex? The API answers with one of the three and a confidence between 0 and 1.

What gets sent is a cleaned summary of the turn, so pasted text cannot steer the classifier:

- Only my own words from the current message. Discord IDs, context headers, code blocks and quoted text are stripped.
- A pasted article or post is replaced with a marker that says one was pasted.
- A short tag when an image is attached. The image itself is never sent.
- The previous message, but only when the new one is a short follow-up.

The request looks like this. I have shortened the criteria; mine are more specific to what my agent does.

```json
{
  "model": "gemini-decision-1",
  "input": "User message:\nwhat time does the game start tonight?",
  "questions": {
    "tier": {
      "type": "choice",
      "instructions": "Classify the complexity of answering this Discord message sent to an assistant.",
      "criteria": {
        "simple": "Quick factual lookups or casual chat: times, schedules, scores, status checks, greetings or short acknowledgements.",
        "moderate": "Summaries, general discussion, explaining how something works, or routine follow-up questions.",
        "complex": "Decisions, recommendations, analysis, reviewing screenshots, or multi-step reasoning and troubleshooting."
      }
    }
  }
}
```

Any answer outside the three tiers, or a confidence that is not a number between 0 and 1, counts as a bad reply and falls back to regex. The call has a 2.5 second timeout.

## What each tier gets

| Tier | Example asks | Gemini | Claude |
| --- | --- | --- | --- |
| Simple, confidence 0.65 or more | Start times, scores, status checks, "thanks" | Gemini 4 Hydrogen, low effort | Sonnet 5.5, low effort |
| Moderate, or simple under 0.65 | Summaries, how something works | Gemini 4 Hydrogen, medium effort | Sonnet 5.5, medium effort |
| Complex | Decisions, analysis, screenshots, multi-step work | Gemini 4 Neon, high effort | Sonnet 5.5, high effort |

On Gemini the tier sets both the model and the effort. On Claude it only sets the effort. Switching Claude models mid-conversation would throw away the prompt cache, so it always stays on Sonnet. Every model and effort is checked against an allowlist before it is used.

## Floors: only ever up

After the API answers, a set of floors can raise the tier but never lower it:

| Floor | When | Result |
| --- | --- | --- |
| High stakes | The regex sees a decision or a review I care about getting right, but the API said simple or moderate | Forced to complex: Neon, high |
| Image | A screenshot is attached | At least Neon, medium. High if complex. |
| Setup | The API said simple but the message sets up a job | Raised to moderate |
| Confidence | The API said simple with confidence under 0.65 | Raised to moderate |

If anything goes wrong, the router steps aside. A timeout, an HTTP error, a bad reply, no API key or an empty cleaned message all fall back to the regex classifier with no model swap. If the API says the account is out of credit, the router also waits five minutes before trying again.

## What the first two days showed

This is a small sample: 21 classified messages over two days.

| API said | Floor | Ran on | Messages |
| --- | --- | --- | --- |
| Complex | none | Neon, high | 13 |
| Simple | High stakes | Neon, high | 6 |
| Simple | Confidence | Hydrogen, medium | 1 |
| Simple | none | Hydrogen, low | 1 |

- Each classifier call used about 620 input tokens on average (the largest was 1,213).
- Average confidence was 0.79, and the lowest was 0.46.
- There were no fallbacks to regex in that window.

The main finding: the API called 8 messages simple, and 6 of those were short questions the high stakes floor caught. The classifier tends to underrate short questions that still need careful thought, so the floor is doing real work. Most messages still end up on the strongest model, which is the right way for this to be wrong.
