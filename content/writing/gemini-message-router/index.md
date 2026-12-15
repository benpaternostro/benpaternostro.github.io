+++
title = "Letting Gemini decide how hard my betting bot should think"
date = 2026-12-15
description = "How my Discord sports bot uses a Gemini classifier to pick the model and thinking effort for each message, without ever downgrading a real bet."
draft = true
+++

I run a sports betting assistant called Darren on Discord. It is built on the Hermes agent and answers everything from "what time does the game start?" to "should I take this multi?". Those two questions need very different amounts of thought, so I wanted each message to go to the right model at the right effort.

Quick lookups go to a cheap, fast model. Betting calls go to the strongest one. And when real money is involved, nothing is allowed to make the answer worse.

## How a message is routed

[![Flow diagram: a Discord message is cleaned, sent to the Gemini Decisions API, then floors and an allowlist are applied before the reply runs. Errors fall back to a regex classifier.](routing-flow.png)](routing-flow.png)

Every chat message is cleaned, classified, floored and checked before the model is set. If the classifier fails, the old regex classifier sets the effort and the model stays as it was.

Some turns skip routing completely: scheduled jobs, subagents, and any message where I ask for an effort level myself ("quick answer", "use maximum reasoning").

## The classifier call

Each message makes one call to Google's Gemini Decisions API (`gemini-decision-1`) with a single question: is this simple, moderate or complex? The API answers with one of the three and a confidence between 0 and 1.

What gets sent is a cleaned summary of the turn, so pasted text cannot steer the classifier:

- Only my own words from the current message. Discord IDs, context headers, code blocks and quoted text are stripped.
- A pasted article or post is replaced with a marker that says one was pasted.
- Short tags for "sports channel" and "image or bet slip attached". The image itself is never sent.
- The previous message, but only when the new one is a short follow-up.

This is the request:

```json
{
  "model": "gemini-decision-1",
  "input": "[Context: sports channel]\nUser message:\nshould I back the Oilers tonight?",
  "questions": {
    "tier": {
      "type": "choice",
      "instructions": "Classify the complexity and betting-decision depth required to answer this Discord message sent to Darren, a sports betting assistant.",
      "criteria": {
        "simple": "Quick factual lookups or casual banter with no betting advice or analysis: live scores, game start times, schedules, injury lists, Sportsbet links, balance/bankroll/open-bet checks, greetings, or short acknowledgements.",
        "moderate": "Game recaps, slate summaries, general sports discussion, explaining how something works, or routine follow-up questions that do not ask for a betting pick or stake decision.",
        "complex": "Betting decisions, picks, player props, multis/SGMs, cash-out or hedge advice, staking/Kelly sizing, odds or value analysis, grading or reviewing bet outcomes, bet slip screenshots, or multi-step reasoning and troubleshooting."
      }
    }
  }
}
```

The example message is made up. The rest is the payload as the code builds it.

Any answer outside the three tiers, or a confidence that is not a number between 0 and 1, counts as a bad reply and falls back to regex. The call has a 2.5 second timeout.

## What each tier gets

| Tier | Example asks | Gemini | Claude |
| --- | --- | --- | --- |
| Simple, confidence 0.65 or more | Scores, start times, open bets, "thanks" | Gemini 4 Hydrogen, low effort | Sonnet 5.5, low effort |
| Moderate, or simple under 0.65 | Recaps, slate summaries, how something works | Gemini 4 Hydrogen, medium effort | Sonnet 5.5, medium effort |
| Complex | Picks, props, multis, cash-outs, staking, grading slips | Gemini 4 Neon, high effort | Sonnet 5.5, high effort |

On Gemini the tier sets both the model and the effort. On Claude it only sets the effort. Switching Claude models mid-conversation would throw away the prompt cache, so it always stays on Sonnet. Every model and effort is checked against an allowlist before it is used.

## Floors: only ever up

After the API answers, a set of floors can raise the tier but never lower it:

| Floor | When | Result |
| --- | --- | --- |
| Bet | The regex sees a bet decision, a bet grading or a picks request, but the API said simple or moderate | Forced to complex: Neon, high |
| Image | A screenshot or bet slip is attached | At least Neon, medium. High if complex. |
| Setup | The API said simple but the message sets up a job | Raised to moderate |
| Confidence | The API said simple with confidence under 0.65 | Raised to moderate |

If anything goes wrong, the router steps aside. A timeout, an HTTP error, a bad reply, no API key or an empty cleaned message all fall back to the regex classifier with no model swap. If the API says the account is out of credit, the router also waits five minutes before trying again.

## What the first two days showed

This is a small sample: 21 classified messages over two days.

| API said | Floor | Ran on | Messages |
| --- | --- | --- | --- |
| Complex | none | Neon, high | 13 |
| Simple | Bet | Neon, high | 6 |
| Simple | Confidence | Hydrogen, medium | 1 |
| Simple | none | Hydrogen, low | 1 |

- Each classifier call used about 620 input tokens on average (the largest was 1,213).
- Average confidence was 0.79, and the lowest was 0.46.
- There were no fallbacks to regex in that window.

The main finding: the API called 8 messages simple, and 6 of those were betting questions the bet floor caught. The classifier tends to underrate short betting questions like "thoughts on X?", so the floor is doing real work. In practice, almost everything still runs on the strongest model, which for a betting bot is the right way to be wrong.
