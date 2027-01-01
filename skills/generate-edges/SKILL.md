---
name: generate-edges
description: In a flash card site (a folder with site.toml), add concept links to edges.json for a card, or for every card with few or none
allowed-tools: Read, Edit, Glob, Bash
---

Generate edges for: $ARGUMENTS

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Identify the cards

If a card path or ID is given, use that card. Otherwise read `SITE/edges.json` and glob `SITE/cards/**/*.md`, and take every card that appears in no edge or only one.

## Step 2 — Read context

Read each target card in full, then the titles, topics and tags of the others, to find 2-4 related cards. Read `edges.json` to avoid duplicates.

## Step 3 — Write the edges

Each edge has:

- **`source`** / **`target`** — card IDs, in whichever direction reads correctly
- **`label`** — a short relationship tag (2-3 words), e.g. *derived via*, *used in*, *extends*, *generalises*
- **`description`** — one plain-English sentence explaining *why* the concepts are linked, from the angle `AUTHORING.md` asks for

A good description says what one concept does for the other; "These concepts are related" does not. Do not create an edge if the pair already exists, the link is trivial or forced, or you cannot describe it specifically.

Keep the file's formatting: 2-space indent, a trailing newline, the existing order, and non-ASCII characters written the way the file already writes them (escaped as `\u2014`, or literal). Rewriting them the other way changes thousands of unrelated lines. When writing with Python:

```python
# ensure_ascii=False if the file holds literal characters
json.dumps(data, indent=2, ensure_ascii=True) + "\n"
```

Check `git diff --stat` afterwards: only the entries you added or changed should show.

## Step 4 — Check and report

Run `uv run flash-cards check SITE`, which reports unknown cards and repeated edges. Report the new edges in a table, grouped by card.
