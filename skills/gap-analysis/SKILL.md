---
name: gap-analysis
description: In a flash card site (a folder with site.toml), find poorly connected cards, unlinked topics and concepts that still need a card
allowed-tools: Read, Glob, Grep, Bash
---

Analyse the site's cards and graph for gaps.

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Load

Read `SITE/edges.json` and list every card with its topic.

## Step 2 — Connectivity

- **Orphaned** cards appear in no edge; **weakly connected** ones in exactly one. Count them by topic
- Find pairs of topics with no edge between them

## Step 3 — Missing concepts

Scan the cards for bold terms and named concepts that have no card of their own. Keep those mentioned by three or more cards, ranked by count, and drop any outside this site's audience.

## Step 4 — Report

Three short sections: orphaned and weakly connected cards (card, topic, edge count), unlinked topic pairs, and suggested new cards (with the cards that mention each). Flag the main issues, not everything.
