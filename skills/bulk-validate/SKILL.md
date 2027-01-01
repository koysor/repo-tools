---
name: bulk-validate
description: In a flash card site (a folder with site.toml), check a whole topic or every card and report a summary
allowed-tools: Read, Glob, Grep, Bash
---

Validate in bulk: $ARGUMENTS (a topic directory; all cards if none)

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Run the checks

The mechanical rules are checked by the engine, so do not re-check them by reading cards:

```bash
uv run flash-cards check SITE                       # every card and edge
uv run flash-cards check SITE SITE/cards/<topic>    # one topic, with warnings
```

## Step 2 — Judge what the checks cannot

For a single topic, read each card and flag any whose sections do not do what `AUTHORING.md` asks of them. For the whole collection, skip this step and say it was skipped, unless the user asks for it.

## Step 3 — Report

The totals, then only the cards with problems:

```
Checked N cards — P passed, F had issues

  card-id
    ✗ Check: the problem
```

Offer to fix what was flagged.
