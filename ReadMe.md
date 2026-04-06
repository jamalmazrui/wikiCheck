# wikiCheck

A free, open-source command-line research tool that queries public web APIs
and produces a structured HTML report about any person or topic, opened
automatically in the default browser.  No account, API key, or subscription
is required.

---

## What it does

Type a person's name or a topic description — with optional extra words for
context — and wikiCheck assembles a report from multiple public sources.  The
report includes an infobox of structured facts, a narrative overview, a key
dates timeline, related topics, books, research papers, and archived
materials, depending on what the sources return.

wikiCheck automatically detects whether the subject is a person, event,
place, organisation, scientific concept, creative work, or a generic topic,
and adapts the report sections accordingly.

---

## Design principle

The full raw query is passed directly to APIs that have massive real-world
training in entity resolution — Wikipedia OpenSearch, Wikidata, and
DuckDuckGo — rather than trying to parse or analyse the query locally.
Those APIs resolve misspellings, mixed name-and-context queries, and
alternate name forms far more reliably than any local heuristic can.

Once a canonical name is resolved (for example, the Wikipedia article title
for the subject), that resolved name is used for **all** subsequent queries
to Open Library, arXiv, Internet Archive, and DuckDuckGo.  This ensures
consistent and correct spelling across every data source.

---

## Data sources

All sources are free and require no account or API key.

| Source | Provides |
|---|---|
| Wikipedia OpenSearch + REST API | Entity resolution, article text, sections, thumbnail |
| MediaWiki Action API | Introductory text, article outline, categories |
| Wikidata | Structured facts: dates, places, occupations, types |
| DuckDuckGo Instant Answers | Abstract narrative and related topics |
| Open Library | Books by and about the subject |
| arXiv | Research papers (scientific topics) |
| Internet Archive | Archived materials (events, works, organisations) |

---

## Requirements

- Windows (the build script produces a `.exe`; the Python source runs on any platform)
- Python 3.8 or later, installed from [python.org](https://www.python.org/), with Python added to the PATH

Optional but recommended:

- `jellyfish` Python package — improves Wikidata candidate ranking via
  Jaro-Winkler name similarity.  Installed automatically by `buildWikiCheck.cmd`.

---

## Building the executable

```
buildWikiCheck.cmd
```

This installs PyInstaller and jellyfish, then builds `dist\wikiCheck.exe` — a
self-contained executable that runs without Python installed on the target machine.
Typical size: 15–20 MB.  Typical build time: 60–90 seconds.

---

## Running from source

No build step required.

```
python wikiCheck.py Mark Riccobono National Federation of the Blind
python wikiCheck.py Jacobus tenBroek disability rights
python wikiCheck.py Battle of Gettysburg Civil War
python wikiCheck.py Americans with Disabilities Act 1990
```

---

## Usage

All words after `wikiCheck` (or `python wikiCheck.py`) are joined into a
single query string.  Quotation marks are optional.

```
wikiCheck Mark Riccobono National Federation of the Blind
wikiCheck Jacobus tenBroek disability rights
wikiCheck Jacobus Tenbroec disability rights   <- misspelling resolved by API
wikiCheck Jamal Mazrui accessibility
wikiCheck Stevie Wonder musician
wikiCheck Helen Keller author disability rights
wikiCheck Battle of Gettysburg Civil War
wikiCheck Americans with Disabilities Act 1990
wikiCheck CRISPR gene editing technology
wikiCheck Great Barrier Reef Australia
```

Adding descriptive words after the name or topic title helps the APIs
disambiguate when multiple subjects share the same name and enriches the
results from sources like Open Library and Internet Archive.

---

## Output

The report is saved as a `.htm` file in the current working directory,
named after the query (spaces become underscores, truncated to 60 characters),
and opened immediately in the default browser.

```
Mark_Riccobono_National_Federation_of_the_Blind.htm
Jacobus_tenBroek_disability_rights.htm
Americans_with_Disabilities_Act_1990.htm
```

---

## Accessibility

The HTML reports are designed with screen reader users in mind.

- Semantic `<section>` elements with `id` attributes for landmark navigation
- Numbered table of contents with anchor links at the top of every report
- Infobox rendered as a proper `<table>` with a `<caption>` element
- Images include descriptive `alt` text
- No JavaScript; no external CSS or font files loaded
- Valid HTML5; renders correctly in any browser

---

## Resolution pipeline (how queries are matched to subjects)

1. **Wikipedia OpenSearch** — the same engine that powers Wikipedia's search
   box — resolves the full raw query to a canonical Wikipedia article title,
   handling misspellings and mixed name-and-context queries natively.

2. **Wikidata entity search** — if OpenSearch succeeds, the Wikidata entity
   is retrieved via the Wikipedia sitelink (most precise).  If OpenSearch
   finds nothing, Wikidata's own label search is tried with the resolved name
   or the raw query as fallback.

3. **Canonical name propagation** — the resolved Wikipedia article title (or
   Wikidata label when no article exists) is used for every subsequent API
   call, so that DuckDuckGo, Open Library, arXiv, and Internet Archive all
   receive the correctly spelled, canonical form of the subject name.

---

## License

MIT License — see `LICENSE.htm` for full text.

---

## Author

Jamal Mazrui  
Chief Accessibility Officer, CurbCutOS  
Seattle, Washington
