---
name: generate-card
description: In a flash card site (a folder with site.toml), write a new card from a concept name, with its edges and learning links, and check it
allowed-tools: Read, Write, Glob, Edit, Bash, WebFetch, WebSearch, Agent
---

Generate a flash card for the concept: $ARGUMENTS

## The site folder

These skills work on one **site folder**: the folder holding `site.toml`, usually the repository root. If the repository holds several and the request does not say which, ask. `SITE` below means that folder; run commands where the `pyproject.toml` that installs `flash-cards` is.

Read first:

- `SITE/site.toml`: the topics (`[topics]`) and the headings every card has (`[sections]`)
- `SITE/AUTHORING.md`: audience and level, language, what each section must do, tags, edge descriptions and preferred sources. If it is missing, follow the repository's `CLAUDE.md` and match the existing cards

A card's ID is its path under `SITE/cards/` without `.md`, such as `topic/card-slug`.

## Step 1 — Choose a topic and check for duplicates

Pick the most appropriate topic from `[topics]`. Glob `SITE/cards/**/*.md` to check no existing card already covers the concept.

## Step 2 — Write the card

Write `SITE/cards/<topic-slug>/<concept-slug>.md`. Use the directory the topic's other cards are in.

```
# Concept Name

**Topic:** <exactly a topic in site.toml>
**Tags:** <3-6 lowercase comma-separated tags>
**Created:** <today's date, YYYY-MM-DD>
**Author:** <model name>

---

## <each heading in [sections] required, in that order>
```

- One concept per card, no padding; keep each section short
- Pitch, spelling and the job of each section come from `AUTHORING.md`
- The summary section (`[sections] summary`) states precisely what the concept is; the formula section (`[sections] formula`) gives the central equation and defines its symbols
- A worked example uses concrete numbers and the formula above it
- **Maths:** `$$...$$` for display and `$...$` for inline, rendered by KaTeX; no MathJax or images of formulae
- **Maths in tables:** no bare `|` inside `$...$` (use `\lvert`, `\rvert`, `\middle\vert`) and no `\begin{...}`; move such formulae to a `$$...$$` block outside the table
- **Currency:** write a dollar sign in prose as `\$`, or it can be read as the start of maths

## Step 3 — Add edges

Read `SITE/edges.json` and the titles and tags of existing cards, and connect the new card to 2-4 related ones. Each edge has:

- **`source`** / **`target`** — card IDs; the new card can be either, whichever direction reads correctly
- **`label`** — a short relationship tag (2-3 words), e.g. *derived via*, *used in*, *extends*
- **`description`** — one plain-English sentence explaining *why* the two concepts are linked, as specific as the best existing ones

Keep the file's formatting: 2-space indent, a trailing newline, the existing order, and non-ASCII characters written the way the file already writes them (escaped as `\u2014`, or literal). Rewriting them the other way changes thousands of unrelated lines. When writing with Python:

```python
# ensure_ascii=False if the file holds literal characters
json.dumps(data, indent=2, ensure_ascii=True) + "\n"
```

Check `git diff --stat` afterwards: only the entries you added or changed should show.

## Step 4 — Add learning resources

Add an entry for the card to `SITE/resources.json`, with two `websites` and two `videos`, each `{"title": "Source — Page title", "url": "..."}`. Use the sources `AUTHORING.md` prefers. Only use URLs you are confident exist; search if unsure, and never guess a video address. Keep the file's formatting as in Step 3.

## Step 5 — Check the links

```bash
uv run flash-cards check-urls SITE --force --card <topic-slug>/<concept-slug>
```

Replace any link that fails and run it again. Do not continue until it passes.

## Step 6 — Check the card

Run the mechanical checks and fix every error and warning:

```bash
uv run flash-cards check SITE SITE/cards/<topic-slug>/<concept-slug>.md
```

Then have the content checked by someone who did not write it. Start one subagent with the Agent tool (a fresh agent, not a fork, so it does not inherit your reasoning) and this prompt:

> Review the flash card at `<card path>`. Do not edit any file. First rework any numerical example yourself from the inputs it states, using Python where that helps, and only then compare your result with the card's. Check also that the definitions and formulae are correct, with every symbol and assumption right, and that the example uses the formula shown. Reply `PASS`, or `FAIL` followed by each error, its correction and the calculation or reasoning that shows it. Report only errors of fact or arithmetic, not style.

On `FAIL`, check each point, fix the ones that are right, re-run the check and send the card to a new subagent. Stop after two rounds: if it still fails, tell the user what is disputed instead of reporting the card as verified. If you cannot start a subagent, say in the summary that the content was not independently checked.

## Step 7 — Load it in the app

The dev server reads cards at startup, so restart it. Stop the old one **by port**, not with `pkill -f`: any pattern matching the server also matches the shell running these commands.

```bash
lsof -ti tcp:5000 | xargs -r kill 2>/dev/null
rm -f SITE/graph.db app.log
uv run flash-cards serve SITE > app.log 2>&1 &
```

A backgrounded server fails silently, and startup parses every card, so poll rather than sleep a fixed time:

```bash
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:5000/card/<new-card-id>")
  [ "$code" = "200" ] && break
  sleep 2
done
if [ "$code" != "200" ]; then echo "FAILED ($code)"; tail -30 app.log; else echo "OK"; fi
```

`FAILED` means something was rejected (a malformed card, an unknown topic or a missing card ID); `app.log` names the file. Fix it and repeat: do not report the card as created until it returns 200. If your tool stops background processes when a call returns, start the server as a background task instead.

## Step 8 — Report and suggest

Report the card path and a table of new edges (source → target, label, description). Then suggest 3-5 related concepts with no card yet that suit this site's audience, one line each.
