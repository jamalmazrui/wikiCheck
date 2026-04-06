# wikiCheck — Announcement

*Copy below for LinkedIn, Facebook, or other social platforms.*

---

I just released **wikiCheck**, a free, open-source command-line research tool
for Windows that lets you look up any person or topic from the command line
and instantly get a structured report in your browser.

**What it does:**
Type a name or topic — including context words — and wikiCheck pulls together
information from Wikipedia, Wikidata, DuckDuckGo, Open Library, arXiv, and
the Internet Archive.  The report includes biographical facts, a narrative
overview, a key dates timeline, related topics, books, research papers, and
archived materials, depending on what the sources return.

**Why I built it:**
I wanted a way to quickly research a person or topic from the keyboard,
without opening a browser, navigating search results, or reading through
multiple pages.  A single command produces a clean, well-organized HTML
report that opens automatically.

**Accessibility first:**
The reports are designed for screen reader users — semantic HTML landmarks,
a linked table of contents, proper table markup for the facts infobox, and
descriptive alt text for images.  No JavaScript, no external dependencies.

**No API keys.  No account.  No cost.**
Every data source is a free public API.  You never need to sign up for
anything.

**Example commands:**

```
wikiCheck Mark Riccobono National Federation of the Blind
wikiCheck Jacobus tenBroek disability rights
wikiCheck Americans with Disabilities Act 1990
wikiCheck Battle of Gettysburg Civil War
wikiCheck CRISPR gene editing technology
```

**How it resolves queries:**
The full query goes directly to Wikipedia's OpenSearch engine — the same
system that powers Wikipedia's own search box — which handles misspellings
and mixed name-and-context queries.  Whatever canonical name it resolves is
then used for every other data source, so Open Library, arXiv, and Internet
Archive all receive the correctly spelled, precise form of the subject name.

**Requirements:** Python 3.8+ on Windows.  Run `buildWikiCheck.cmd` once to
produce a self-contained `wikiCheck.exe` that needs no Python installation to
run.

**GitHub:** https://github.com/jamalmazrui/wikiCheck

Feedback and contributions welcome.

---

*Tags: #accessibility #openSource #commandLine #research #screenReader
#assistiveTechnology #Wikipedia #Python #Windows*
