---
name: validate-links
description: In a flash card site (a folder with site.toml), check every link in resources.json and fix or remove broken ones
allowed-tools: Read, Edit, Bash, WebSearch, WebFetch
---

Check the site's learning links.

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Run

```bash
uv run flash-cards check-urls SITE --force
```

This checks every URL, including YouTube videos that have been removed but still answer `200`. A large site takes many minutes, so run it as a background task. Hosts under `unchecked_domains` in `site.toml` are skipped.

## Step 2 — Report

If everything passes, say so. Otherwise list the card and title of each broken link. A rate limit or timeout is often temporary: check those cards again with `--card <card-id>` before calling a link broken.

## Step 3 — Fix

Offer to replace or remove broken links. After approval, edit only those entries, keeping the file's formatting, and check the cards again.
