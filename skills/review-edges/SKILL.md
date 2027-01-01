---
name: review-edges
description: In a flash card site (a folder with site.toml), audit edges.json for broken references, orphaned cards and weak descriptions
allowed-tools: Read, Glob, Grep, Bash
---

Review the site's edges.

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

1. **Broken references and repeated pairs** — `uv run flash-cards check SITE` reports both
2. **Missing labels or descriptions** — every edge in `SITE/edges.json` needs both
3. **Vague descriptions** — flag those that do not say *why* the concepts are linked
4. **Orphaned cards** — list cards in no edge

Report counts, then the specific problems.
