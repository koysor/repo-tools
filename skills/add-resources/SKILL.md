---
name: add-resources
description: In a flash card site (a folder with site.toml), find cards with no entry in resources.json and add checked website and video links
allowed-tools: Read, Edit, Glob, Grep, Bash, WebSearch, WebFetch
---

Add learning resources to cards that have none: $ARGUMENTS

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Find the cards

Compare the keys of `SITE/resources.json` with the card IDs. With an argument (a topic directory or one card ID), restrict to it.

## Step 2 — Choose links

For each card, read it, then find two websites and two videos. Use the sources `AUTHORING.md` prefers, pitched at its audience. Only include URLs you are confident exist; search if unsure, and never guess a video address.

## Step 3 — Write them

Add each entry under its card ID:

```json
"topic/card-slug": {
  "websites": [{ "title": "Source — Page title", "url": "https://..." }],
  "videos": [{ "title": "Channel — Video title", "url": "https://www.youtube.com/watch?v=..." }]
}
```

Keep the file's formatting: 2-space indent, a trailing newline, the existing order, and non-ASCII characters written the way the file already writes them (escaped as `\u2014`, or literal). Rewriting them the other way changes thousands of unrelated lines. When writing with Python:

```python
# ensure_ascii=False if the file holds literal characters
json.dumps(data, indent=2, ensure_ascii=True) + "\n"
```

Check `git diff --stat` afterwards: only the entries you added or changed should show.

## Step 4 — Check the links

```bash
uv run flash-cards check-urls SITE --force --card <card-id>
```

Replace each broken link and run it again until it passes.

## Step 5 — Report

A table of cards and the number of links added to each.
