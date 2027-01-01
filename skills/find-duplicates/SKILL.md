---
name: find-duplicates
description: In a flash card site (a folder with site.toml), find cards whose concepts overlap and suggest merging or telling them apart
allowed-tools: Read, Glob, Grep
---

Find overlapping cards.

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Index the cards

For each card, take the title, topic, tags and first sentence of the summary section (`[sections] summary`).

## Step 2 — Find candidates

- Titles sharing two or more significant words
- Cards in one topic sharing four or more tags

Read both summary sections of each candidate pair in full.

## Step 3 — Classify

- **Likely duplicate** — one concept explained twice: merge or delete one
- **Partial overlap** — related but distinct: add a sentence telling them apart, and an edge
- **False positive** — different concepts that share words

## Step 4 — Report

Only likely duplicates and partial overlaps, grouped:

```
card-id-1  ←→  card-id-2
Classification: ...
Reason: <one sentence>
Recommendation: <merge | add edge and clarify>
```

Offer to add the edges.
