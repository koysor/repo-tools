---
name: review-card
description: In a flash card site (a folder with site.toml), review a card's content quality and suggest or apply improvements
allowed-tools: Read, Edit, Glob, Grep
---

Review the card: $ARGUMENTS

This is about **content quality**; `validate-card` covers structure.

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Read

Read the card, and a few cards linked to it in `SITE/edges.json` to see the standard around it.

## Step 2 — Assess each section

- Is it correct, and precise enough to tell this concept apart from similar ones?
- Does it avoid empty phrases such as "is an important concept in"?
- Is the formula the most important one, with every symbol defined?
- Does the example use concrete numbers, match the formula and make sense on its own?
- Does each section do the job `AUTHORING.md` gives it, for its audience, without repeating another?

## Step 3 — Propose

For each section that falls short:

```
CURRENT:
<original>

SUGGESTED:
<improved>

REASON: <one sentence>
```

Say which sections are already strong and leave them.

## Step 4 — Apply

Ask which to apply, and edit only those. Do not change the card's structure, metadata or maths delimiters.
