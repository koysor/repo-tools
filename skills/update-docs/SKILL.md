---
name: update-docs
description: In a flash card site (a folder with site.toml), update the card, topic and edge counts in the site's README.md
allowed-tools: Read, Edit, Bash, Glob
---

Update the site's statistics.

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Run

```bash
uv run flash-cards update-stats SITE
```

It rewrites the `N cards · N topics · N concept connections` line and the card counts in the `| Topic | N | … |` table of `SITE/README.md`.

## Step 2 — Deal with warnings

- **A topic has cards but no table row:** add a row, with a short description of its scope
- **Stats line not found:** say so; do not invent one without asking

## Step 3 — Report

The new counts and the rows that changed.
