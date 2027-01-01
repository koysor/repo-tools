---
name: validate-card
description: In a flash card site (a folder with site.toml), check one card or a few against the structure, rendering and authoring rules
allowed-tools: Read, Grep, Glob, Bash
---

Validate: $ARGUMENTS (a card path or ID; all cards if none)

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Run the checks

```bash
uv run flash-cards check SITE SITE/cards/<topic>/<card>.md
```

It checks the title and metadata, the topic, the required headings and their order, American spellings, `\(...\)` delimiters and maths in tables, and warns about tag count and section length. Report its findings as they are; do not re-check these by eye.

## Step 2 — Judge the rest

- A dollar sign in prose that is not escaped as `\$`
- Each section does the job `AUTHORING.md` gives it, at the level it asks for
- The formulae and any worked example are correct
- One concept, no padding

## Step 3 — Report

A checklist with pass or fail for each item, quoting the text of any failure.
