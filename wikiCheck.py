"""
wikiCheck.py  v1.5
==================
Unified public-information research tool.
Accepts any person name or topic description and produces a structured
HTML report opened automatically in the default browser.

v1.5 design principle:
  The full raw query is passed directly to APIs that have massive
  real-world training in entity resolution.  No local parsing,
  no heuristic name extraction, no token-limit rules, no org-signal
  word lists.  The APIs know far more about how queries map to
  entities than any local heuristic can approximate.

Resolution pipeline:
  1. Wikipedia OpenSearch  -- the engine behind Wikipedia's own search
     box.  Handles misspellings, mixed name+context queries, and
     disambiguation natively.  Returns the canonical article title.
  2. Wikipedia full-text search  -- fallback when OpenSearch returns
     nothing; broader coverage of redirects and alternate titles.
  3. Wikidata wbsearchentities  -- used with the resolved Wikipedia
     title (most precise) or the raw query (broadest).  Provides
     structured facts and, if no Wikipedia article exists, a canonical
     label from Wikidata's own entity index.

Once a canonical name is resolved by any of the above, it is used
for ALL downstream queries: DuckDuckGo, Open Library, arXiv, and
Internet Archive.  This ensures consistent, correct spelling and
form across every data source.

Dependencies:
  jellyfish  (optional; pip install jellyfish — improves scoring)
  All other dependencies are Python standard library.

Build self-contained Windows executable:
  buildWikiCheck.bat

Usage (quotes optional; full query is passed as-is to the APIs):
  wikiCheck.exe Mark Riccobono National Federation of the Blind
  wikiCheck.exe Jacobus tenBroek disability rights
  wikiCheck.exe Jacobus Tenbroec disability    <- misspelling, resolved by API
  wikiCheck.exe Jamal Mazrui accessibility
  wikiCheck.exe Stevie Wonder musician
  wikiCheck.exe Battle of Gettysburg Civil War
  wikiCheck.exe Americans with Disabilities Act 1990
  wikiCheck.exe CRISPR gene editing technology
"""

import difflib, json, os, re, sys, time, urllib.parse, urllib.request, webbrowser
import xml.etree.ElementTree as ET
from datetime import datetime

try:
    import jellyfish
    c_bJellyfish = True
except ImportError:
    c_bJellyfish = False

# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  CONSTANTS                                                              ║
# ╚══════════════════════════════════════════════════════════════════════════╝

c_sAppName          = "wikiCheck"
c_sVersion          = "1.6"
c_sUserAgent        = f"{c_sAppName}/{c_sVersion} (public research tool; no key required)"
c_sOutputExt        = ".htm"
c_nDelaySecs        = 1.0
c_nWdDelaySecs      = 0.3
c_nDupeThreshold    = 0.52
c_iMaxSearchResults = 8
c_iMaxBooks         = 10
c_iMaxRelated       = 10
c_iMaxCategories    = 30
c_iMaxSections      = 25
c_iMaxFacts         = 3
c_iMaxArxiv         = 8
c_iMaxArchive       = 6
c_iMaxOpenAlex      = 8    # open-access academic papers with PDF links
c_iMaxGutendex      = 6    # Project Gutenberg public-domain books with PDF links

# Minimum similarity score to accept a Wikidata candidate
c_nWdMinScore       = 0.55

# ── Wikidata combined property set ───────────────────────────────────────────
c_dWdPropsAll = {
    "P569": "Born",          "P19":  "Place of birth",
    "P570": "Died",          "P20":  "Place of death",
    "P21":  "Gender",        "P27":  "Citizenship / Nationality",
    "P106": "Occupation",    "P69":  "Educated at",
    "P108": "Employer",      "P26":  "Spouse",
    "P40":  "Children",      "P22":  "Father",
    "P25":  "Mother",
    "P31":  "Type",          "P585": "Date",
    "P580": "Start date",    "P582": "End date",
    "P571": "Inception / Founded",  "P576": "Dissolved / Abolished",
    "P577": "Publication / Release date",
    "P17":  "Country",       "P131": "Located in",
    "P276": "Location",      "P112": "Founded by",
    "P749": "Parent organisation",  "P50":  "Author",
    "P57":  "Director",      "P86":  "Composer / Songwriter",
    "P136": "Genre",         "P856": "Website",
}

c_lPersonPropOrder = [
    "P569","P19","P570","P20","P21","P27",
    "P106","P69","P108","P26","P40","P22","P25","P856",
]

c_lTopicPropOrder = [
    "P31","P585","P580","P582","P571","P576","P577",
    "P569","P570",
    "P17","P131","P276","P19","P20",
    "P112","P749","P50","P57","P86","P136",
    "P27","P106","P856",
]

c_dGenderPronouns = {
    "Q6581097": ("He",   "was"),   "Q6581072": ("She",  "was"),
    "Q1052281": ("She",  "was"),   "Q2449503": ("He",   "was"),
    "Q48270":   ("They", "were"),
}

c_dTypeKeywords = {
    "human":"person","person":"person","individual":"person",
    "city":"place","municipality":"place","country":"place","nation":"place",
    "island":"place","village":"place","region":"place","district":"place",
    "mountain":"place","river":"place","lake":"place","ocean":"place",
    "battle":"event","war":"event","conflict":"event","occurrence":"event",
    "event":"event","disaster":"event","earthquake":"event","hurricane":"event",
    "ceremony":"event","election":"event","revolution":"event",
    "film":"work","movie":"work","album":"work","song":"work","musical":"work",
    "novel":"work","book":"work","television":"work","painting":"work",
    "artwork":"work","software":"work","video game":"work",
    "organization":"org","company":"org","corporation":"org",
    "enterprise":"org","foundation":"org","association":"org",
    "party":"org","institution":"org","university":"org","college":"org",
    "theory":"science","concept":"science","scientific":"science",
    "chemical":"science","disease":"science","syndrome":"science",
    "species":"science","gene":"science","protein":"science",
    "phenomenon":"science","technology":"science","algorithm":"science",
}

c_lSciCatKeywords = [
    "physics","chemistry","biology","mathematics","computing","medicine",
    "neuroscience","astronomy","ecology","genetics","computer science",
    "engineering","technology","artificial intelligence","machine learning",
    "quantum","molecular","biochemistry",
]

c_lCatNoisePrefixes = [
    "All ","Articles","CS1","Good articles","Harv",
    "Pages ","Short description","Use ","Webarchive","Wikipedia ",
]

# ── Shared CSS ────────────────────────────────────────────────────────────────
c_sCSS = """
* { box-sizing: border-box; }
body {
    font-family: Georgia, 'Times New Roman', serif;
    max-width: 960px; margin: 2em auto; padding: 0 1.2em;
    line-height: 1.75; color: #1a1a1a; background: #fff;
}
h1 { font-size: 2em; border-bottom: 3px solid #333;
     padding-bottom: .3em; margin-bottom: .2em; }
h2 { font-size: 1.35em; border-bottom: 1px solid #bbb;
     padding-bottom: .2em; margin-top: 2.2em; color: #222; }
h3 { font-size: 1.05em; margin-top: 1.3em; color: #444; }
.tagline { font-size: 1.1em; color: #555; font-style: italic;
           margin: .1em 0 .6em; }
.meta { color: #777; font-size: .85em; font-family: Arial, sans-serif;
        margin: .2em 0; }
.notice { background: #fff8e1; border-left: 4px solid #f9a825;
          padding: .5em 1em; margin: .5em 0 1.2em;
          font-family: Arial, sans-serif; font-size: .9em; color: #555; }
nav { background: #f8f8f8; border: 1px solid #ddd;
      padding: .8em 1.4em; margin-bottom: 2em;
      font-family: Arial, sans-serif; font-size: .95em; }
nav h2 { font-size: 1em; margin: 0 0 .4em; border: none;
         text-transform: uppercase; letter-spacing: .05em; color: #555; }
nav ol { margin: 0; padding-left: 1.5em; columns: 2; column-gap: 2em; }
nav li { margin: .2em 0; break-inside: avoid; }
.facts-box { float: right; clear: right; margin: 0 0 1.2em 1.8em;
             width: 270px; border: 1px solid #bbb;
             font-family: Arial, sans-serif; font-size: .87em;
             background: #f9f9f9; }
.facts-box caption { background: #446; color: #fff; font-weight: bold;
                     padding: .35em .6em; text-align: center;
                     caption-side: top; font-size: 1em; }
.facts-box td { padding: .3em .5em; border-top: 1px solid #ddd;
                vertical-align: top; }
.facts-box td:first-child { font-weight: bold; width: 44%; color: #444; }
.synth-intro { background: #f4f4f4; border-left: 4px solid #669;
               padding: .6em 1em; margin: 0 0 1em;
               font-family: Arial, sans-serif; font-size: .97em;
               color: #333; }
.intro-wrap { display: flex; gap: 1.5em; align-items: flex-start; }
.intro-text  { flex: 1 1 0; min-width: 0; }
.intro-thumb { flex: 0 0 auto; width: 175px; border: 1px solid #ccc;
               padding: 4px; background: #fafafa; text-align: center; }
.intro-thumb img  { max-width: 100%; display: block; }
.intro-thumb figcaption { font-size: .75em; color: #777;
                          font-family: Arial, sans-serif; margin-top: 4px; }
.timeline { list-style: none; padding: 0; margin: .5em 0; }
.timeline li { display: flex; gap: 1em; padding: .4em 0;
               border-bottom: 1px dotted #ccc;
               font-family: Arial, sans-serif; font-size: .93em; }
.timeline li:last-child { border-bottom: none; }
.tl-label { font-weight: bold; color: #446; min-width: 160px; flex: 0 0 auto; }
.paper-item { margin-bottom: 1.1em; padding-bottom: 1em;
              border-bottom: 1px solid #eee;
              font-family: Arial, sans-serif; font-size: .92em; }
.paper-item:last-child { border-bottom: none; }
.paper-title { font-weight: bold; margin: 0; }
.paper-meta  { color: #666; font-size: .9em; margin: .15em 0; }
.paper-summary { color: #333; font-size: .9em; margin: .2em 0; }
.archive-item { margin-bottom: .9em; font-family: Arial, sans-serif;
                font-size: .92em; }
table.data-table { border-collapse: collapse; width: 100%;
                   margin: .6em 0; font-family: Arial, sans-serif;
                   font-size: .92em; }
table.data-table th, table.data-table td {
    text-align: left; padding: .35em .7em; border: 1px solid #ccc; }
table.data-table th { background: #eee; font-weight: bold; }
table.data-table tr:nth-child(even) td { background: #fafafa; }
.book-subhead { font-size: .95em; font-style: italic; color: #555;
                margin: 1em 0 .3em; font-family: Arial, sans-serif; }
footer { margin-top: 3em; padding-top: .8em; border-top: 1px solid #ccc;
         color: #888; font-size: .82em; font-family: Arial, sans-serif; }
ul, ol { margin: .4em 0; padding-left: 1.6em; }
li { margin: .25em 0; }
@media (max-width: 640px) {
    .intro-wrap { flex-direction: column-reverse; }
    .intro-thumb { width: 100%; max-width: 240px; }
    .facts-box   { float: none; width: 100%; margin: 0 0 1.2em; }
    nav ol       { columns: 1; }
    .tl-label    { min-width: 110px; }
}
"""

# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  HTTP HELPERS                                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def fetchJson(sUrl):
    oReq = urllib.request.Request(
        sUrl, headers={"User-Agent": c_sUserAgent, "Accept": "application/json"}
    )
    with urllib.request.urlopen(oReq, timeout=15) as oResp:
        return json.loads(oResp.read().decode("utf-8"))


def safeFetchJson(sUrl):
    try:
        return fetchJson(sUrl)
    except Exception as oErr:
        print(f"    Warning: {sUrl[:72]}: {oErr}")
        return {}


def safeFetchText(sUrl):
    try:
        oReq = urllib.request.Request(sUrl, headers={"User-Agent": c_sUserAgent})
        with urllib.request.urlopen(oReq, timeout=15) as oResp:
            return oResp.read().decode("utf-8")
    except Exception as oErr:
        print(f"    Warning: {sUrl[:72]}: {oErr}")
        return ""


def pause(nSecs=None):
    time.sleep(nSecs if nSecs is not None else c_nDelaySecs)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  SIMILARITY (used only for Wikidata candidate ranking)                  ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def strSim(sA, sB):
    """Jaro-Winkler if jellyfish available, otherwise difflib ratio."""
    sAn = re.sub(r"[^a-z0-9 ]", " ", sA.lower()).strip()
    sBn = re.sub(r"[^a-z0-9 ]", " ", sB.lower()).strip()
    if c_bJellyfish:
        return jellyfish.jaro_winkler_similarity(sAn, sBn)
    return difflib.SequenceMatcher(None, sAn, sBn).ratio()


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  WIKIPEDIA — OpenSearch resolution (primary)                            ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def wikiOpenSearchResolve(sQuery):
    """
    Pass the full raw query to Wikipedia's OpenSearch API — the same engine
    that powers Wikipedia's own search box.  It handles misspellings, mixed
    person-name + context queries, and disambiguation natively.

    Returns a list of (title, description, url) tuples for the top results,
    or an empty list if nothing was found.
    """
    sUrl = (
        "https://en.wikipedia.org/w/api.php"
        f"?action=opensearch&search={urllib.parse.quote(sQuery)}"
        f"&limit={c_iMaxSearchResults}&suggest=true&format=json"
        "&namespace=0"
    )
    lResult = safeFetchJson(sUrl)
    # OpenSearch returns [query, [titles], [descriptions], [urls]]
    if not isinstance(lResult, list) or len(lResult) < 4:
        return []
    lTitles = lResult[1] or []
    lDescs  = lResult[2] or []
    lUrls   = lResult[3] or []
    lOut = []
    for i, sTitle in enumerate(lTitles):
        sDesc = lDescs[i] if i < len(lDescs) else ""
        sUrl  = lUrls[i]  if i < len(lUrls)  else ""
        lOut.append((sTitle, sDesc, sUrl))
    return lOut


def searchWikipedia(sQuery):
    """Full-text MediaWiki search — broader fallback coverage."""
    sUrl = (
        "https://en.wikipedia.org/w/api.php"
        f"?action=query&list=search&srsearch={urllib.parse.quote(sQuery)}"
        f"&srlimit={c_iMaxSearchResults}&redirects=true&format=json"
    )
    return safeFetchJson(sUrl).get("query", {}).get("search", [])


def resolveWikiTitle(sTitle):
    """Follow any Wikipedia redirect, return canonical title."""
    sUrl = (
        "https://en.wikipedia.org/w/api.php"
        f"?action=query&titles={urllib.parse.quote(sTitle)}"
        "&redirects=true&format=json"
    )
    dResult = safeFetchJson(sUrl)
    lRedirects  = dResult.get("query", {}).get("redirects",   [])
    lNormalised = dResult.get("query", {}).get("normalized",  [])
    if lRedirects:
        return lRedirects[-1].get("to", sTitle)
    if lNormalised:
        return lNormalised[-1].get("to", sTitle)
    return sTitle


def getWikipediaSummary(sTitle):
    sUrl = ("https://en.wikipedia.org/api/rest_v1/page/summary/"
            + urllib.parse.quote(sTitle.replace(" ", "_")))
    return safeFetchJson(sUrl)


def getWikipediaIntro(sTitle):
    sUrl = (
        "https://en.wikipedia.org/w/api.php"
        f"?action=query&titles={urllib.parse.quote(sTitle)}"
        "&prop=extracts&exintro=true&explaintext=true&format=json"
    )
    lPages = list(safeFetchJson(sUrl).get("query", {}).get("pages", {}).values())
    return lPages[0].get("extract", "") if lPages else ""


def getWikipediaSections(sTitle):
    sUrl = (
        "https://en.wikipedia.org/w/api.php"
        f"?action=parse&page={urllib.parse.quote(sTitle)}&prop=sections&format=json"
    )
    return safeFetchJson(sUrl).get("parse", {}).get("sections", [])


def getWikipediaCategories(sTitle):
    sUrl = (
        "https://en.wikipedia.org/w/api.php"
        f"?action=query&titles={urllib.parse.quote(sTitle)}"
        f"&prop=categories&cllimit={c_iMaxCategories}&format=json"
    )
    lPages = list(safeFetchJson(sUrl).get("query", {}).get("pages", {}).values())
    if not lPages:
        return []
    lOut = []
    for dCat in lPages[0].get("categories", []):
        sName = dCat.get("title", "").replace("Category:", "")
        if not any(sName.startswith(s) for s in c_lCatNoisePrefixes):
            lOut.append(sName)
    return sorted(lOut)


def fetchWikipediaArticle(sTitle):
    """Fetch all article content for a confirmed Wikipedia title."""
    dSummary = getWikipediaSummary(sTitle); pause()
    sExtract  = dSummary.get("extract", "")
    if not sExtract:
        sExtract = getWikipediaIntro(sTitle); pause()
    else:
        pause()
    lSections   = getWikipediaSections(sTitle);   pause()
    lCategories = getWikipediaCategories(sTitle); pause()
    return {
        "sDescription": dSummary.get("description", ""),
        "sExtract":     sExtract,
        "sThumbnail":   dSummary.get("thumbnail", {}).get("source", ""),
        "sWikiUrl":     (dSummary.get("content_urls",{}) or {}).get("desktop",{}).get("page",""),
        "lSections":    lSections,
        "lCategories":  lCategories,
    }


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  WIKIDATA                                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def searchWikidataEntities(sQuery, iLimit=5):
    """Search Wikidata by label and alias — handles variants and misspellings."""
    sUrl = (
        "https://www.wikidata.org/w/api.php"
        f"?action=wbsearchentities&search={urllib.parse.quote(sQuery)}"
        f"&language=en&format=json&limit={iLimit}&type=item"
    )
    return safeFetchJson(sUrl).get("search", [])


def getWikidataEntityByQid(sQid):
    sUrl = (
        "https://www.wikidata.org/w/api.php"
        f"?action=wbgetentities&ids={urllib.parse.quote(sQid)}"
        "&props=claims|descriptions|sitelinks&languages=en&format=json"
    )
    lEntities = list(safeFetchJson(sUrl).get("entities", {}).values())
    if lEntities and "missing" not in lEntities[0]:
        return lEntities[0]
    return {}


def getWikidataEntityByTitle(sTitle):
    sUrl = (
        "https://www.wikidata.org/w/api.php"
        f"?action=wbgetentities&sites=enwiki&titles={urllib.parse.quote(sTitle)}"
        "&props=claims|descriptions&languages=en&format=json"
    )
    lEntities = list(safeFetchJson(sUrl).get("entities", {}).values())
    if lEntities and "missing" not in lEntities[0]:
        return lEntities[0]
    return {}


def getWikipediaTitleFromWikidataEntity(dEntity):
    """Extract English Wikipedia article title from Wikidata sitelinks."""
    return dEntity.get("sitelinks", {}).get("enwiki", {}).get("title", "")


def resolveWikidataLabel(sQid):
    sUrl = (
        "https://www.wikidata.org/w/api.php"
        f"?action=wbgetentities&ids={sQid}&props=labels&languages=en&format=json"
    )
    oEnt = safeFetchJson(sUrl).get("entities", {}).get(sQid, {})
    return oEnt.get("labels", {}).get("en", {}).get("value", "") or sQid


def extractWikidataFacts(dEntity):
    dClaims = dEntity.get("claims", {})
    dRaw    = {}
    for sPropId in c_dWdPropsAll:
        lClaims = dClaims.get(sPropId, [])
        lValues, lQids = [], []
        for dClaim in lClaims[:c_iMaxFacts]:
            dDv   = dClaim.get("mainsnak", {}).get("datavalue", {})
            sType = dDv.get("type", "")
            vRaw  = dDv.get("value", "")
            sVal  = ""
            if sType == "wikibase-entityid":
                sQid = vRaw.get("id", "") if isinstance(vRaw, dict) else ""
                if sQid:
                    sVal = resolveWikidataLabel(sQid)
                    lQids.append(sQid)
                    pause(c_nWdDelaySecs)
            elif sType == "time":
                sTime = vRaw.get("time", "") if isinstance(vRaw, dict) else ""
                sVal  = sTime.lstrip("+").split("T")[0] if sTime else ""
            elif sType == "string":
                sVal = str(vRaw)
            elif sType == "monolingualtext":
                sVal = vRaw.get("text", "") if isinstance(vRaw, dict) else ""
            elif sType == "globe-coordinate":
                if isinstance(vRaw, dict):
                    sVal = f"{vRaw.get('latitude',0):.4f}, {vRaw.get('longitude',0):.4f}"
            if sVal:
                lValues.append(sVal)
        if lValues:
            dRaw[sPropId] = {"values": lValues, "qids": lQids}

    sP31Label   = " ".join(dRaw.get("P31", {}).get("values", [])).lower()
    sEntityType = "generic"
    for sKeyword, sTag in c_dTypeKeywords.items():
        if sKeyword in sP31Label:
            sEntityType = sTag; break
    if sEntityType == "generic" and ("P569" in dRaw or "P570" in dRaw):
        sEntityType = "person"
    return dRaw, sEntityType


def buildFactsList(dRaw, sEntityType):
    lOrder = c_lPersonPropOrder if sEntityType == "person" else c_lTopicPropOrder
    return [(c_dWdPropsAll[p], "; ".join(dRaw[p]["values"]))
            for p in lOrder if p in dRaw]


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  OTHER DATA SOURCES                                                     ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def getDuckDuckGo(sQuery):
    sUrl = ("https://api.duckduckgo.com/"
            f"?q={urllib.parse.quote(sQuery)}&format=json&no_html=1&skip_disambig=1")
    return safeFetchJson(sUrl)


def searchOpenLibrary(sQuery):
    sUrl = ("https://openlibrary.org/search.json"
            f"?q={urllib.parse.quote(sQuery)}&limit={c_iMaxBooks}"
            "&fields=title,author_name,first_publish_year,key")
    return safeFetchJson(sUrl).get("docs", [])


def searchArxiv(sQuery):
    sUrl = ("https://export.arxiv.org/api/query"
            f"?search_query=all:{urllib.parse.quote(sQuery)}"
            f"&max_results={c_iMaxArxiv}&sortBy=relevance&sortOrder=descending")
    sXml = safeFetchText(sUrl)
    if not sXml:
        return []
    sNs  = "{http://www.w3.org/2005/Atom}"
    lOut = []
    try:
        oRoot = ET.fromstring(sXml)
        for oE in oRoot.findall(f"{sNs}entry"):
            sTitle   = (oE.findtext(f"{sNs}title")   or "").strip()
            sSummary = (oE.findtext(f"{sNs}summary") or "").strip()
            sPubl    = (oE.findtext(f"{sNs}published") or "")[:10]
            sLink    = ""
            for oLink in oE.findall(f"{sNs}link"):
                if oLink.get("type") == "text/html":
                    sLink = oLink.get("href", ""); break
            if not sLink:
                oL = oE.find(f"{sNs}link")
                if oL is not None: sLink = oL.get("href", "")
            lAuthors = [(oA.findtext(f"{sNs}name") or "").strip()
                        for oA in oE.findall(f"{sNs}author")]
            if sTitle:
                lOut.append({"title": sTitle, "authors": lAuthors,
                             "summary": sSummary, "link": sLink,
                             "published": sPubl})
    except ET.ParseError as oErr:
        print(f"    Warning: arXiv XML parse error: {oErr}")
    return lOut


def searchInternetArchive(sQuery):
    sUrl = ("https://archive.org/advancedsearch.php"
            f"?q={urllib.parse.quote(sQuery)}&output=json&rows={c_iMaxArchive}"
            "&fl=title,description,identifier,date,mediatype&sort[]=downloads+desc")
    return safeFetchJson(sUrl).get("response", {}).get("docs", [])


def searchOpenAlex(sQuery):
    """
    Search OpenAlex for open-access academic works that have a direct PDF link.
    OpenAlex is a free, keyless scholarly knowledge graph covering 200M+ works.
    We request only open-access records and prefer those with a pdf_url.
    The User-Agent identifies the tool; no API key or account is needed.
    """
    sUrl = (
        "https://api.openalex.org/works"
        f"?search={urllib.parse.quote(sQuery)}"
        f"&filter=open_access.is_oa:true"
        f"&per-page={c_iMaxOpenAlex}"
        f"&sort=relevance_score:desc"
        f"&select=title,doi,publication_year,authorships,"
        f"best_oa_location,open_access,primary_location"
    )
    dResult = safeFetchJson(sUrl)
    lWorks  = dResult.get("results", [])
    lOut    = []
    for dWork in lWorks:
        sTitle    = (dWork.get("title") or "").strip()
        sYear     = str(dWork.get("publication_year") or "")
        sDoi      = dWork.get("doi") or ""
        lAuthors  = [
            dA.get("author", {}).get("display_name", "")
            for dA in (dWork.get("authorships") or [])[:4]
            if dA.get("author", {}).get("display_name")
        ]
        # Prefer best_oa_location; fall back to open_access.oa_url
        dBestOa   = dWork.get("best_oa_location") or {}
        sPdfUrl   = dBestOa.get("pdf_url") or ""
        sLandUrl  = dBestOa.get("landing_page_url") or ""
        if not sPdfUrl:
            sPdfUrl = (dWork.get("open_access") or {}).get("oa_url") or ""
        if sTitle:
            lOut.append({
                "title":   sTitle,
                "authors": lAuthors,
                "year":    sYear,
                "doi":     sDoi,
                "pdfUrl":  sPdfUrl,
                "landUrl": sLandUrl,
            })
    # Sort: entries with direct PDF URLs first
    lOut.sort(key=lambda d: (0 if d["pdfUrl"] else 1))
    return lOut


def searchGutendex(sQuery):
    """
    Search Project Gutenberg via Gutendex — a free, keyless REST API.
    Returns public-domain books with direct download links including PDF.
    Useful for subjects with significant public-domain literary or
    biographical coverage (classic authors, historical figures, events).
    """
    sUrl = (
        "https://gutendex.com/books/"
        f"?search={urllib.parse.quote(sQuery)}"
        f"&mime_type=application%2Fpdf"   # prefer records that have a PDF
    )
    lBooks = safeFetchJson(sUrl).get("results", [])
    lOut   = []
    for dBook in lBooks[:c_iMaxGutendex]:
        sTitle   = (dBook.get("title") or "").strip()
        lAuthors = [
            a.get("name","") for a in (dBook.get("authors") or [])
        ]
        dFormats = dBook.get("formats") or {}
        # Look for a PDF download URL in the formats dict
        sPdfUrl  = ""
        for sKey, sVal in dFormats.items():
            if "pdf" in sKey.lower() and sVal:
                sPdfUrl = sVal; break
        sReadUrl = dFormats.get("text/html", "") or dFormats.get("text/plain; charset=utf-8", "")
        if sTitle:
            lOut.append({
                "title":   sTitle,
                "authors": lAuthors,
                "pdfUrl":  sPdfUrl,
                "readUrl": sReadUrl,
            })
    return lOut


def isCategoryScientific(lCategories):
    sCatText = " ".join(lCategories).lower()
    return any(sKw in sCatText for sKw in c_lSciCatKeywords)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  DEDUPLICATION                                                          ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def wordSet(sText):
    c_setStop = {
        "a","an","and","are","as","at","be","been","by","for","from",
        "has","have","he","her","him","his","in","is","it","its","of",
        "on","or","she","that","the","their","they","this","to","was",
        "were","which","who","with",
    }
    return {w for w in re.findall(r"[a-z]+", sText.lower())
            if w not in c_setStop and len(w) > 2}


def overlapRatio(sA, sB):
    setA, setB = wordSet(sA), wordSet(sB)
    if not setA or not setB: return 0.0
    nU = len(setA | setB)
    return len(setA & setB) / nU if nU else 0.0


def isDuplicate(sNew, lSeen):
    return any(overlapRatio(sNew, s) >= c_nDupeThreshold for s in lSeen)


def filterRelated(lAll, sMainTitle, lSeenTexts):
    sSlug = sMainTitle.replace(" ", "_")
    lOut  = []
    for dT in lAll:
        sUrl  = dT.get("FirstURL", "")
        sText = dT.get("Text", "")
        if not sText or not sUrl or sSlug in sUrl: continue
        if isDuplicate(sText, lSeenTexts): continue
        lOut.append(dT)
        lSeenTexts.append(sText)
    return lOut


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  DATE + HTML HELPERS                                                    ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def fmtDate(sRaw):
    sClean = sRaw.lstrip("+").split("T")[0]
    sParts = sClean.split("-")
    if len(sParts) == 3 and sParts[1] not in ("00","") and sParts[2] not in ("00",""):
        try:
            oDt = datetime.strptime(sClean, "%Y-%m-%d")
            return oDt.strftime("%B {d}, %Y").replace("{d}", str(oDt.day))
        except Exception:
            pass
    return sParts[0] if sParts else sRaw


def isDateStr(s):
    return bool(s) and (s[0].isdigit() or s.startswith("+"))


def he(s):
    return (str(s).replace("&","&amp;").replace("<","&lt;")
                  .replace(">","&gt;").replace('"',"&quot;"))


def ue(s):
    return urllib.parse.quote(str(s))


def sanitizeFilename(sQuery):
    sBase = "".join(c if c.isalnum() or c in "._- " else "_" for c in sQuery)
    return sBase.strip().replace(" ", "_")[:60]


def openReport(sPath):
    print(f"\nReport written to: {sPath}")
    print("Opening in default browser...")
    webbrowser.open(sPath)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  SYNTHESIS                                                              ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def buildSyntheticIntro(sTitle, sDescription, lFacts, dRaw, sEntityType):
    dFM = {lbl: val for lbl, val in lFacts}

    def firstVal(lPids):
        for sPid in lPids:
            lV = dRaw.get(sPid, {}).get("values", [])
            if lV: return lV[0]
        return ""

    lSentences = []
    if sDescription:
        sOpen = sDescription.strip()
        sOpen = sOpen[0].upper() + sOpen[1:]
        if not sOpen.endswith("."): sOpen += "."
        lSentences.append(sOpen)

    if sEntityType == "person":
        sPronoun, sWasWere = "They", "were"
        for sQid in dRaw.get("P21", {}).get("qids", []):
            if sQid in c_dGenderPronouns:
                sPronoun, sWasWere = c_dGenderPronouns[sQid]; break
        sBorn, sPlace = firstVal(["P569"]), firstVal(["P19"])
        sDied, sDpl   = firstVal(["P570"]), firstVal(["P20"])
        lParts = []
        if sBorn:
            sB = fmtDate(sBorn) if isDateStr(sBorn) else sBorn
            lParts.append(f"born {sB}" + (f" in {sPlace}" if sPlace else ""))
        if sDied:
            sD = fmtDate(sDied) if isDateStr(sDied) else sDied
            lParts.append(f"died {sD}" + (f" in {sDpl}" if sDpl else ""))
        if lParts:
            lSentences.append(f"{sPronoun} {sWasWere} {', and '.join(lParts)}.")

    elif sEntityType == "event":
        sStart = firstVal(["P580","P585"])
        sEnd   = firstVal(["P582"])
        sLoc   = firstVal(["P276","P131","P17"])
        lParts = []
        if sStart: lParts.append(f"began on {fmtDate(sStart)}" if isDateStr(sStart) else f"began {sStart}")
        if sEnd:   lParts.append(f"ended on {fmtDate(sEnd)}"   if isDateStr(sEnd)   else f"ended {sEnd}")
        if sLoc and not sDescription: lParts.append(f"took place in {sLoc}")
        if lParts: lSentences.append(f"{sTitle}: {'; '.join(lParts)}.")

    elif sEntityType == "place":
        sLoc  = firstVal(["P131","P17"])
        sType = dFM.get("Type","")
        if sLoc and not sDescription:
            lSentences.append(f"{sTitle} is" + (f" a {sType.lower()}" if sType else "") + f" located in {sLoc}.")

    elif sEntityType == "org":
        sFounded, sFoundedBy = firstVal(["P571"]), firstVal(["P112"])
        sCountry = firstVal(["P17"])
        lParts = []
        if sFounded:   lParts.append(f"founded in {fmtDate(sFounded)}" if isDateStr(sFounded) else f"founded {sFounded}")
        if sFoundedBy: lParts.append(f"by {sFoundedBy}")
        if sCountry:   lParts.append(f"based in {sCountry}")
        if lParts and not sDescription:
            lSentences.append(f"{sTitle} was {' '.join(lParts)}.")

    elif sEntityType == "work":
        sCreator = firstVal(["P50","P57","P86"])
        sDate    = firstVal(["P577","P571"])
        sGenre   = firstVal(["P136"])
        sType    = dFM.get("Type","")
        lParts   = [sType.lower() if sType else ""]
        if sCreator: lParts.append(f"by {sCreator}")
        if sDate:    lParts.append(f"released {fmtDate(sDate)}" if isDateStr(sDate) else f"released {sDate}")
        if sGenre:   lParts.append(f"({sGenre})")
        lParts = [x for x in lParts if x]
        if lParts and not sDescription:
            lSentences.append(f"{sTitle} is a {' '.join(lParts)}.")

    return " ".join(lSentences)


def buildKeyDates(dRaw):
    c_lDatePids = [
        ("P585","Date"),("P580","Start date"),("P582","End date"),
        ("P571","Inception / Founded"),("P576","Dissolved / Abolished"),
        ("P577","Publication / Release date"),
        ("P569","Date of birth"),("P570","Date of death"),
    ]
    lDates, dSeen = [], set()
    for sPid, sLabel in c_lDatePids:
        for sVal in dRaw.get(sPid, {}).get("values", []):
            if isDateStr(sVal) and sVal not in dSeen:
                lDates.append((sLabel, fmtDate(sVal), sVal))
                dSeen.add(sVal)
    if len(lDates) < 2: return []
    lDates.sort(key=lambda t: t[2])
    return [(sLabel, sFmt) for sLabel, sFmt, _ in lDates]


def classifyBooks(lBooks, sResolvedName):
    """Split Open Library results into by-person / about-person."""
    sLast = sResolvedName.split()[-1].lower() if sResolvedName else ""
    lBy, lAbout = [], []
    for dBook in lBooks:
        bBy = sLast and any(sLast in a.lower() for a in dBook.get("author_name", []))
        (lBy if bBy else lAbout).append(dBook)
    return lBy, lAbout


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  REPORT FRAGMENT EMITTERS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def emitDocHead(lH, sTitle):
    lH += ["<!DOCTYPE html>", '<html lang="en"><head>',
           '<meta charset="UTF-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
           f"<title>{he(c_sAppName)}: {he(sTitle)}</title>",
           f"<style>{c_sCSS}</style>", "</head><body>"]


def emitPageHeader(lH, sTitle, sDescription, sEntityType, sQuery, sNow):
    lH.append(f"<h1>{he(sTitle)}</h1>")
    if sDescription:
        lH.append(f'<p class="tagline">{he(sDescription)}</p>')
    sBadge = (f'Type: <strong>{he(sEntityType)}</strong> &bull; '
              if sEntityType and sEntityType != "generic" else "")
    lH.append(
        f'<p class="meta">{sBadge}{he(c_sAppName)} {he(c_sVersion)} report'
        f' &bull; {he(sNow)} &bull; Query: <em>{he(sQuery)}</em></p>'
    )


def emitToc(lH, lToc):
    lH.append('<nav aria-label="Table of contents"><h2>Contents</h2><ol>')
    for sAnchor, sLabel in lToc:
        lH.append(f'<li><a href="#{sAnchor}">{he(sLabel)}</a></li>')
    lH.append("</ol></nav>")


def emitFactsBox(lH, lFacts, sTitle):
    lH += [f'<table class="facts-box" id="facts">',
           f'<caption>{he(sTitle)}</caption><tbody>']
    for sAttr, sVal in lFacts:
        if sAttr == "Website":
            lH.append(f'<tr><td>{he(sAttr)}</td>'
                      f'<td><a href="{he(sVal)}">{he(sVal[:44])}</a></td></tr>')
        else:
            lH.append(f"<tr><td>{he(sAttr)}</td><td>{he(sVal)}</td></tr>")
    lH.append("</tbody></table>")


def emitNarrative(lH, sId, sHeading, sSynthIntro, sExtract,
                  sThumbnail, sTitle, sWikiUrl, sNarrativeSource,
                  bWikiFound, lNotices):
    lH.append(f'<section id="{sId}"><h2>{he(sHeading)}</h2>')
    for sNotice in lNotices:
        lH.append(f'<p class="notice">{sNotice}</p>')
    if sSynthIntro:
        lH.append(f'<p class="synth-intro">{he(sSynthIntro)}</p>')
    lH.append('<div class="intro-wrap">')
    if sThumbnail:
        lH.append(f'<figure class="intro-thumb">'
                  f'<img src="{he(sThumbnail)}" alt="{he(sTitle)}">'
                  f'<figcaption>{he(sTitle)}</figcaption></figure>')
    lH.append('<div class="intro-text">')
    if sExtract:
        for sPara in [p.strip() for p in sExtract.split("\n") if p.strip()]:
            lH.append(f"<p>{he(sPara)}</p>")
        if sNarrativeSource and not bWikiFound:
            lH.append(f'<p class="meta">Source: {he(sNarrativeSource)}</p>')
    if sWikiUrl:
        lH.append(f'<p><a href="{he(sWikiUrl)}">Full Wikipedia article &#8599;</a></p>')
    lH.append("</div></div></section>")


def emitKeyDates(lH, lKeyDates):
    lH.append('<section id="dates"><h2>Key Dates</h2><ul class="timeline">')
    for sLabel, sDate in lKeyDates:
        lH.append(f'<li><span class="tl-label">{he(sLabel)}</span>'
                  f'<span class="tl-date">{he(sDate)}</span></li>')
    lH.append("</ul></section>")


def emitSections(lH, lTopSections):
    lH.append('<section id="structure"><h2>Article Outline</h2>')
    lH.append('<p class="meta">Top-level structure of the Wikipedia article.</p><ul>')
    for dSec in lTopSections[:c_iMaxSections]:
        iLvl  = int(dSec.get("toclevel", 1))
        sNum  = dSec.get("number", "")
        sLine = dSec.get("line", "")
        sPad  = "\u00a0\u00a0\u00a0\u00a0" * (iLvl - 1)
        lH.append(f"<li>{sPad}{he(sNum)}&nbsp;{he(sLine)}</li>")
    lH.append("</ul></section>")


def emitCategories(lH, lCategories):
    lH.append('<section id="categories"><h2>Categories</h2><ul>')
    for sCat in lCategories:
        lH.append(f'<li><a href="https://en.wikipedia.org/wiki/Category:{ue(sCat)}">'
                  f'{he(sCat)}</a></li>')
    lH.append("</ul></section>")


def emitRelated(lH, lRelated):
    lH.append('<section id="related"><h2>Related Topics</h2><ul>')
    for dT in lRelated:
        sText = dT.get("Text", "")
        sUrl  = dT.get("FirstURL", "")
        lH.append(f'<li><a href="{he(sUrl)}">{he(sText)}</a></li>'
                  if sUrl else f"<li>{he(sText)}</li>")
    lH.append("</ul></section>")


def emitBookTable(lH, lBookList):
    lH += ['<table class="data-table"><thead><tr>',
           '<th scope="col">Title</th>',
           '<th scope="col">Author(s)</th>',
           '<th scope="col">Year</th>',
           '</tr></thead><tbody>']
    for dBook in lBookList:
        sBkTitle = dBook.get("title", "")
        sAuthors = "; ".join(dBook.get("author_name", [])[:3])
        sYear    = str(dBook.get("first_publish_year", ""))
        sKey     = dBook.get("key", "")
        sBkUrl   = f"https://openlibrary.org{sKey}" if sKey else ""
        sCell    = (f'<a href="{he(sBkUrl)}">{he(sBkTitle)}</a>'
                    if sBkUrl else he(sBkTitle))
        lH.append(f"<tr><td>{sCell}</td><td>{he(sAuthors)}</td>"
                  f"<td>{he(sYear)}</td></tr>")
    lH.append("</tbody></table>")


def emitPapers(lH, lArxiv):
    lH.append('<section id="papers"><h2>Research Papers (arXiv)</h2>')
    lH.append('<p class="meta">From arXiv preprint server. '
              'PDF links open the full paper directly.</p>')
    for dP in lArxiv:
        sPTitle  = dP.get("title", "")
        sAuthors = "; ".join(dP.get("authors", [])[:4])
        sSummary = dP.get("summary", "")[:300]
        sPLink   = dP.get("link", "")
        sPubl    = dP.get("published", "")
        # Derive direct PDF URL from abs URL: /abs/ → /pdf/
        sPdfLink = re.sub(r"arxiv\.org/abs/", "arxiv.org/pdf/", sPLink) if sPLink else ""
        lH.append('<div class="paper-item">')
        if sPLink:
            lH.append(f'<p class="paper-title"><a href="{he(sPLink)}">{he(sPTitle)}</a></p>')
        else:
            lH.append(f'<p class="paper-title">{he(sPTitle)}</p>')
        if sAuthors or sPubl:
            lH.append(f'<p class="paper-meta">{he(sAuthors)}'
                      + (f' &bull; {he(sPubl)}' if sPubl else "")
                      + (f' &bull; <a href="{he(sPdfLink)}">PDF &#8599;</a>' if sPdfLink else "")
                      + "</p>")
        if sSummary:
            lH.append(f'<p class="paper-summary">{he(sSummary)}&hellip;</p>')
        lH.append("</div>")
    lH.append("</section>")


def emitOpenAlexDocs(lH, lDocs):
    lH.append('<section id="oadocs"><h2>Open Access Documents</h2>')
    lH.append('<p class="meta">From OpenAlex. All records are open access; '
              'PDF links open the full document directly where available.</p>')
    for dDoc in lDocs:
        sTitle   = dDoc.get("title", "")
        sAuthors = "; ".join(dDoc.get("authors", []))
        sYear    = dDoc.get("year", "")
        sPdfUrl  = dDoc.get("pdfUrl", "")
        sLandUrl = dDoc.get("landUrl", "")
        sDoi     = dDoc.get("doi", "")
        lH.append('<div class="paper-item">')
        # Title linked to PDF if available, else to landing page, else plain
        if sPdfUrl:
            lH.append(f'<p class="paper-title">'
                      f'<a href="{he(sPdfUrl)}">{he(sTitle)}</a></p>')
        elif sLandUrl:
            lH.append(f'<p class="paper-title">'
                      f'<a href="{he(sLandUrl)}">{he(sTitle)}</a></p>')
        else:
            lH.append(f'<p class="paper-title">{he(sTitle)}</p>')
        # Meta line: authors, year, PDF badge, DOI
        lMeta = []
        if sAuthors: lMeta.append(he(sAuthors))
        if sYear:    lMeta.append(he(sYear))
        if sPdfUrl:  lMeta.append(f'<a href="{he(sPdfUrl)}">&#128196; PDF</a>')
        if sLandUrl and not sPdfUrl:
            lMeta.append(f'<a href="{he(sLandUrl)}">Full text &#8599;</a>')
        if sDoi:
            lMeta.append(f'<a href="{he(sDoi)}">DOI &#8599;</a>')
        if lMeta:
            lH.append(f'<p class="paper-meta">{" &bull; ".join(lMeta)}</p>')
        lH.append("</div>")
    lH.append("</section>")


def emitGutendexBooks(lH, lBooks):
    lH.append('<section id="gutenberg"><h2>Project Gutenberg</h2>')
    lH.append('<p class="meta">Public-domain books from Project Gutenberg. '
              'PDF links download the full text.</p>')
    lH += ['<table class="data-table"><thead><tr>',
           '<th scope="col">Title</th>',
           '<th scope="col">Author(s)</th>',
           '<th scope="col">Formats</th>',
           '</tr></thead><tbody>']
    for dBook in lBooks:
        sTitle   = dBook.get("title", "")
        sAuthors = "; ".join(dBook.get("authors", []))
        sPdfUrl  = dBook.get("pdfUrl", "")
        sReadUrl = dBook.get("readUrl", "")
        lLinks   = []
        if sPdfUrl:  lLinks.append(f'<a href="{he(sPdfUrl)}">PDF</a>')
        if sReadUrl: lLinks.append(f'<a href="{he(sReadUrl)}">Read online</a>')
        sLinks = " &bull; ".join(lLinks) if lLinks else "—"
        lH.append(f"<tr><td>{he(sTitle)}</td><td>{he(sAuthors)}</td>"
                  f"<td>{sLinks}</td></tr>")
    lH.append("</tbody></table></section>")


def emitArchive(lH, lArchive):
    lH.append('<section id="archive"><h2>Archived Materials</h2>')
    lH.append('<p class="meta">From the Internet Archive.</p>')
    for dItem in lArchive:
        sItemTitle = dItem.get("title", "")
        sDesc      = (dItem.get("description","") or "")[:180]
        sIdent     = dItem.get("identifier","")
        sDate      = dItem.get("date","")
        sMedia     = dItem.get("mediatype","")
        sItemUrl   = f"https://archive.org/details/{ue(sIdent)}" if sIdent else ""
        lH.append('<div class="archive-item">')
        lH.append(f'<a href="{he(sItemUrl)}">{he(sItemTitle)}</a>'
                  if sItemUrl else he(sItemTitle))
        sMeta = " &bull; ".join(x for x in [he(sMedia), he(sDate)] if x)
        if sMeta: lH.append(f' <span class="meta">({sMeta})</span>')
        if sDesc:  lH.append(f'<br><span class="meta">{he(sDesc)}</span>')
        lH.append("</div>")
    lH.append("</section>")


def emitOtherWiki(lH, lOpenSearchResults, sExtract):
    lH.append('<section id="also"><h2>Other Wikipedia Results</h2>')
    lH.append('<p class="meta">Additional Wikipedia articles for the same query.</p><ul>')
    for sTitle, sDesc, sUrl in lOpenSearchResults[1:]:
        if sUrl and not isDuplicate(sTitle + " " + sDesc, [sExtract]):
            lH.append(f'<li><a href="{he(sUrl)}">{he(sTitle)}</a>'
                      + (f' &mdash; {he(sDesc)}' if sDesc else "") + "</li>")
    lH.append("</ul></section>")


def emitSources(lH, sWikiUrl, sTitle, sDdgAbstractUrl="",
                bArxiv=False, bOaDocs=False, bGutenberg=False, bArchive=False):
    lH.append('<section id="sources"><h2>Sources</h2><ul>')
    if sWikiUrl:
        lH.append(f'<li><a href="{he(sWikiUrl)}">Wikipedia: {he(sTitle)}</a></li>')
    lH.append('<li><a href="https://www.wikidata.org/">Wikidata</a> (structured facts)</li>')
    if sDdgAbstractUrl:
        lH.append(f'<li><a href="{he(sDdgAbstractUrl)}">{he(sDdgAbstractUrl)}</a> (narrative text)</li>')
    lH.append('<li><a href="https://duckduckgo.com/">DuckDuckGo Instant Answers</a> (related topics)</li>')
    lH.append('<li><a href="https://openlibrary.org/">Open Library</a> (books)</li>')
    if bArxiv:
        lH.append('<li><a href="https://arxiv.org/">arXiv</a> (research papers with PDF links)</li>')
    if bOaDocs:
        lH.append('<li><a href="https://openalex.org/">OpenAlex</a> (open access documents with PDF links)</li>')
    if bGutenberg:
        lH.append('<li><a href="https://www.gutenberg.org/">Project Gutenberg</a> via '
                  '<a href="https://gutendex.com/">Gutendex API</a> (public domain books with PDF links)</li>')
    if bArchive:
        lH.append('<li><a href="https://archive.org/">Internet Archive</a> (archived materials)</li>')
    lH.append("</ul></section>")


def emitFooter(lH):
    lH.append(
        f"<footer><p>Generated by {he(c_sAppName)} {he(c_sVersion)}. "
        "All content sourced from public APIs requiring no account or API key. "
        "Report contains only publicly available information.</p></footer>"
        "</body></html>"
    )


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  REPORT BUILDER                                                         ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def buildReport(
    sQuery, sResolvedName,
    sWikiTitle, sWikiDescription, sWikiExtract,
    sThumbnail, sWikiUrl,
    lOpenSearchResults, lSections, lCategories,
    bWikiFound,
    lFacts, dRaw, sEntityType,
    dDdg, lBooks, lArxiv, lArchive, lOaDocs, lGutenberg
):
    sTitle       = sWikiTitle or sResolvedName or sQuery
    sDescription = sWikiDescription or dDdg.get("Heading", "")

    sExtract, sNarrativeSource, sDdgAbstractUrl = sWikiExtract, "", ""
    if not sExtract:
        sDdgAbstract = dDdg.get("Abstract", "")
        if sDdgAbstract:
            sExtract         = sDdgAbstract
            sNarrativeSource = dDdg.get("AbstractSource", "DuckDuckGo")
            sDdgAbstractUrl  = dDdg.get("AbstractURL", "")

    sNow         = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    sSynthIntro  = buildSyntheticIntro(sTitle, sDescription, lFacts, dRaw, sEntityType)
    lTopSections = [d for d in lSections if int(d.get("toclevel",99)) <= 2]
    bPerson      = (sEntityType == "person")
    lKeyDates    = [] if bPerson else buildKeyDates(dRaw)

    if bPerson:
        lByPerson, lAboutPerson = classifyBooks(lBooks, sTitle)
        lFlatBooks = []
    else:
        lByPerson = lAboutPerson = []
        lFlatBooks = lBooks

    lSeenTexts  = [sExtract] if sExtract else []
    lAllRelated = [t for t in dDdg.get("RelatedTopics",[])
                   if isinstance(t,dict) and t.get("Text")]
    lRelated    = filterRelated(lAllRelated, sTitle, lSeenTexts)[:c_iMaxRelated]
    lArxivFilt  = [p for p in lArxiv
                   if not isDuplicate(p.get("summary",""), [sExtract])]

    lNotices = []
    if not bWikiFound:
        lNotices.append(
            "&#9432; No Wikipedia article was found for this query. "
            "The report draws on Wikidata, DuckDuckGo, and Open Library."
        )
        if sNarrativeSource:
            lNotices.append(
                f"&#9432; Narrative text sourced from {he(sNarrativeSource)} "
                "rather than Wikipedia."
            )

    sMainSection = "biography" if bPerson else "overview"
    sMainLabel   = "Biography"  if bPerson else "Overview"
    lToc = [(sMainSection, sMainLabel)]
    if lFacts:                            lToc.append(("facts",      "Quick Facts"))
    if lKeyDates:                         lToc.append(("dates",      "Key Dates"))
    if lTopSections:                      lToc.append(("structure",  "Article Outline"))
    if lCategories:                       lToc.append(("categories", "Categories"))
    if lRelated:                          lToc.append(("related",    "Related Topics"))
    if lByPerson or lAboutPerson or lFlatBooks:
        lToc.append(("books", "Books"))
    if lArxivFilt:                        lToc.append(("papers",     "Research Papers (arXiv)"))
    if lOaDocs:                           lToc.append(("oadocs",     "Open Access Documents"))
    if lGutenberg:                        lToc.append(("gutenberg",  "Project Gutenberg"))
    if lArchive:                          lToc.append(("archive",    "Archived Materials"))
    if len(lOpenSearchResults) > 1:       lToc.append(("also",       "Other Wikipedia Results"))
    lToc.append(("sources", "Sources"))

    lH = []
    emitDocHead(lH, sTitle)
    emitPageHeader(lH, sTitle, sDescription, sEntityType, sQuery, sNow)
    emitToc(lH, lToc)

    if lFacts:
        emitFactsBox(lH, lFacts, sTitle)

    emitNarrative(lH, sMainSection, sMainLabel, sSynthIntro, sExtract,
                  sThumbnail, sTitle, sWikiUrl, sNarrativeSource,
                  bWikiFound, lNotices)

    if lKeyDates:    emitKeyDates(lH, lKeyDates)
    if lTopSections: emitSections(lH, lTopSections)
    if lCategories:  emitCategories(lH, lCategories)
    if lRelated:     emitRelated(lH, lRelated)

    if bPerson and (lByPerson or lAboutPerson):
        lH.append('<section id="books"><h2>Books</h2>')
        if lByPerson:
            lH.append('<p class="book-subhead">Written by this person</p>')
            emitBookTable(lH, lByPerson)
        if lAboutPerson:
            lH.append('<p class="book-subhead">About or related to this person</p>')
            emitBookTable(lH, lAboutPerson)
        lH.append("</section>")
    elif lFlatBooks:
        lH.append('<section id="books"><h2>Books</h2>')
        emitBookTable(lH, lFlatBooks)
        lH.append("</section>")

    if lArxivFilt: emitPapers(lH, lArxivFilt)
    if lOaDocs:    emitOpenAlexDocs(lH, lOaDocs)
    if lGutenberg: emitGutendexBooks(lH, lGutenberg)
    if lArchive:   emitArchive(lH, lArchive)

    if len(lOpenSearchResults) > 1:
        emitOtherWiki(lH, lOpenSearchResults, sExtract)

    emitSources(lH, sWikiUrl, sTitle, sDdgAbstractUrl,
                bArxiv=bool(lArxivFilt), bOaDocs=bool(lOaDocs),
                bGutenberg=bool(lGutenberg), bArchive=bool(lArchive))
    emitFooter(lH)
    return "\n".join(lH)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  MAIN                                                                   ║
# ╚══════════════════════════════════════════════════════════════════════════╝

def main():
    if len(sys.argv) < 2:
        print(f"Usage: {c_sAppName} <person name or topic description>")
        print("  Quotes are optional. All words after the command are joined.")
        print(f"  {c_sAppName} Mark Riccobono National Federation of the Blind")
        print(f"  {c_sAppName} Jacobus tenBroek disability rights")
        print(f"  {c_sAppName} Jacobus Tenbroec disability   <- misspelling resolved by API")
        print(f"  {c_sAppName} Jamal Mazrui accessibility")
        print(f"  {c_sAppName} Stevie Wonder musician")
        print(f"  {c_sAppName} Battle of Gettysburg Civil War")
        sys.exit(1)

    sQuery = " ".join(sys.argv[1:])
    print(f"{c_sAppName} v{c_sVersion}: researching: {sQuery}")
    print("  Resolution loop: OpenSearch → DuckDuckGo → Wikidata → full-text")
    print("  Every resolved name is fed back to Wikipedia before moving on.")

    # ── Shared pipeline state ───────────────────────────────────────────────
    bWikiFound        = False
    lOpenSearchResults= []
    sWikiTitle        = ""
    sWikiDescription  = ""
    sWikiExtract      = ""
    sThumbnail        = ""
    sWikiUrl          = ""
    lSections         = []
    lCategories       = []
    dWikidata         = {}
    dDdg              = {}    # fetched early as a resolution source
    sResolvedName     = ""    # canonical name propagated to all downstream queries

    # ── Shared helper: attempt Wikipedia fetch for a given term ─────────────
    # Called after any source resolves a name.  Updates shared state if an
    # article is found.  No-op if Wikipedia is already found.
    def tryWikipedia(sTerm, sSource):
        nonlocal bWikiFound, lOpenSearchResults, sWikiTitle, sWikiDescription
        nonlocal sWikiExtract, sThumbnail, sWikiUrl, lSections, lCategories
        nonlocal sResolvedName
        if bWikiFound or not sTerm or not sTerm.strip():
            return
        lResults = wikiOpenSearchResolve(sTerm)
        pause()
        if lResults:
            sTop       = lResults[0][0]
            sCanonical = resolveWikiTitle(sTop)
            print(f"  Wikipedia via {sSource}: {sCanonical!r}")
            lOpenSearchResults = lResults
            sWikiTitle         = sCanonical
            sResolvedName      = sCanonical
            bWikiFound         = True
            dArt               = fetchWikipediaArticle(sCanonical)
            sWikiDescription   = dArt["sDescription"]
            sWikiExtract       = dArt["sExtract"]
            sThumbnail         = dArt["sThumbnail"]
            sWikiUrl           = dArt["sWikiUrl"]
            lSections          = dArt["lSections"]
            lCategories        = dArt["lCategories"]
        else:
            pause(0)   # no extra delay; tryWikipedia already paused once

    # Helper: fetch Wikipedia directly by title (bypasses OpenSearch).
    # Used when a source gives us a Wikipedia URL rather than a search term.
    def fetchWikipediaByTitle(sTitle, sSource):
        nonlocal bWikiFound, lOpenSearchResults, sWikiTitle, sWikiDescription
        nonlocal sWikiExtract, sThumbnail, sWikiUrl, lSections, lCategories
        nonlocal sResolvedName
        if bWikiFound or not sTitle:
            return
        sCanonical = resolveWikiTitle(sTitle)
        print(f"  Wikipedia via {sSource} URL: {sCanonical!r}")
        lOpenSearchResults = [(sCanonical, "", "")]
        sWikiTitle         = sCanonical
        sResolvedName      = sCanonical
        bWikiFound         = True
        dArt               = fetchWikipediaArticle(sCanonical)
        sWikiDescription   = dArt["sDescription"]
        sWikiExtract       = dArt["sExtract"]
        sThumbnail         = dArt["sThumbnail"]
        sWikiUrl           = dArt["sWikiUrl"]
        lSections          = dArt["lSections"]
        lCategories        = dArt["lCategories"]
        pause()

    # ══════════════════════════════════════════════════════════════════════
    # RESOLUTION STEP 1: Wikipedia OpenSearch with raw query
    # The most direct path — handles most well-formed or lightly misspelled
    # queries in one call.
    # ══════════════════════════════════════════════════════════════════════
    print("  [1] Wikipedia OpenSearch (raw query)...")
    tryWikipedia(sQuery, "OpenSearch/raw query")

    # ══════════════════════════════════════════════════════════════════════
    # RESOLUTION STEP 2: DuckDuckGo
    #
    # Called early as a resolution source, not just for related topics.
    # DuckDuckGo's Heading field gives the canonical subject name (e.g.
    # "Srinivasa Ramanujan" for a query like "Ramanugen mathematician").
    # Its AbstractURL often points directly to the Wikipedia article.
    # Either result drives a second Wikipedia attempt if the first failed.
    # ══════════════════════════════════════════════════════════════════════
    print("  [2] DuckDuckGo resolution...")
    dDdg = getDuckDuckGo(sQuery)
    pause()

    if not bWikiFound:
        # Path A: DuckDuckGo gave a Wikipedia AbstractURL — fetch it directly
        sDdgAbsUrl = dDdg.get("AbstractURL", "")
        if sDdgAbsUrl and "wikipedia.org/wiki/" in sDdgAbsUrl:
            sTitleFromUrl = urllib.parse.unquote(
                sDdgAbsUrl.split("/wiki/", 1)[-1]
            ).replace("_", " ").split("#")[0].strip()
            fetchWikipediaByTitle(sTitleFromUrl, "DuckDuckGo AbstractURL")

        # Path B: DuckDuckGo gave a Heading — try OpenSearch with it
        if not bWikiFound:
            sDdgHeading = dDdg.get("Heading", "").strip()
            if sDdgHeading:
                if not sResolvedName:
                    sResolvedName = sDdgHeading
                print(f"  DuckDuckGo heading: {sDdgHeading!r}")
                tryWikipedia(sDdgHeading, "DuckDuckGo Heading")

    # ══════════════════════════════════════════════════════════════════════
    # RESOLUTION STEP 3: Wikidata
    #
    # Search Wikidata with the best available name.  Any new name Wikidata
    # resolves (label or sitelink) is immediately fed back to Wikipedia.
    # ══════════════════════════════════════════════════════════════════════
    print("  [3] Wikidata...")

    if bWikiFound:
        # We have a Wikipedia title — look up Wikidata via sitelink (precise)
        dWikidata = getWikidataEntityByTitle(sWikiTitle)
        pause(c_nWdDelaySecs)
    else:
        # Search Wikidata by label using best name available
        sWdQuery = sResolvedName if sResolvedName else sQuery
        print(f"  Wikidata entity search: {sWdQuery!r}")
        lWdMatches = searchWikidataEntities(sWdQuery)
        pause(c_nWdDelaySecs)
        if not lWdMatches and sWdQuery != sQuery:
            lWdMatches = searchWikidataEntities(sQuery)
            pause(c_nWdDelaySecs)

        if lWdMatches:
            sScoreTarget = sResolvedName or sQuery
            lScored = sorted(
                [(strSim(sScoreTarget, m.get("label","")), m)
                 for m in lWdMatches],
                key=lambda t: t[0], reverse=True
            )
            nBestScore, dBest = lScored[0]
            if nBestScore >= c_nWdMinScore:
                sQid     = dBest.get("id","")
                sWdLabel = dBest.get("label","")
                sWdDesc  = dBest.get("description","")
                print(f"  Wikidata: {sWdLabel} ({sWdDesc})  score={nBestScore:.2f}")
                if sQid:
                    dWikidata = getWikidataEntityByQid(sQid)
                    pause(c_nWdDelaySecs)
                    if not sResolvedName:
                        sResolvedName    = sWdLabel
                    if not sWikiDescription:
                        sWikiDescription = sWdDesc

                    # Sub-step 3a: try Wikipedia via Wikidata sitelink
                    sLinked = getWikipediaTitleFromWikidataEntity(dWikidata)
                    if sLinked:
                        fetchWikipediaByTitle(sLinked, "Wikidata sitelink")

                    # Sub-step 3b: if sitelink absent, try OpenSearch with
                    # the Wikidata label — a new name the raw query didn't
                    # surface
                    if not bWikiFound:
                        tryWikipedia(sWdLabel, "Wikidata label")
            else:
                print(f"  Wikidata: best score {nBestScore:.2f} below threshold.")
        else:
            print("  Wikidata: no matches found.")

    # ══════════════════════════════════════════════════════════════════════
    # RESOLUTION STEP 4: Wikipedia full-text search (last resort)
    #
    # Broader than OpenSearch; covers article text and alternate titles.
    # Takes the top result without a relevance check — at this point any
    # Wikipedia article is better than none.
    # ══════════════════════════════════════════════════════════════════════
    if not bWikiFound:
        print("  [4] Wikipedia full-text search (last resort)...")
        lSearchResults = searchWikipedia(sResolvedName or sQuery)
        pause()
        if lSearchResults:
            sTop       = lSearchResults[0].get("title","")
            sCanonical = resolveWikiTitle(sTop)
            print(f"  Full-text: {sCanonical!r}")
            fetchWikipediaByTitle(sCanonical, "full-text search")
            if not lOpenSearchResults:
                lOpenSearchResults = [(sCanonical,"","")]
        else:
            print("  No Wikipedia article found by any method.")

    # ── Entity type and structured facts ───────────────────────────────────
    if dWikidata:
        dRaw, sEntityType = extractWikidataFacts(dWikidata)
    else:
        dRaw, sEntityType = {}, "generic"

    if sEntityType == "generic" and isCategoryScientific(lCategories):
        sEntityType = "science"
    print(f"  Entity type : {sEntityType}")
    lFacts = buildFactsList(dRaw, sEntityType)

    # ── Canonical resolved name summary ────────────────────────────────────
    # sResolvedName is now the best canonical form from any source.
    # All remaining queries use it.
    sResolvedName = sResolvedName or sWikiTitle or sQuery
    print(f"  Resolved name: {sResolvedName!r}")

    # ── Downstream sources — all use sResolvedName ─────────────────────────
    # DuckDuckGo was already called for resolution; if it returned results
    # using the raw query, re-query with the resolved name for a better
    # abstract when the resolved name differs meaningfully from the query.
    if sResolvedName and sResolvedName.lower() != sQuery.lower():
        sDdgHeadingNow = dDdg.get("Heading","").strip()
        if not sDdgHeadingNow or sDdgHeadingNow.lower() != sResolvedName.lower():
            print(f"  Re-querying DuckDuckGo with resolved name...")
            dDdg = getDuckDuckGo(sResolvedName)
            pause()

    print("  [5] Open Library books...")
    lBooks = searchOpenLibrary(sResolvedName);  pause()

    print("  [6] Additional sources...")
    lArxiv, lArchive, lOaDocs, lGutenberg = [], [], [], []
    if sEntityType in ("science","generic"):
        print("    arXiv...")
        lArxiv = searchArxiv(sResolvedName);  pause()
    if sEntityType in ("event","work","org","generic"):
        print("    Internet Archive...")
        lArchive = searchInternetArchive(sResolvedName)

    print("    OpenAlex (open access PDFs)...")
    lOaDocs = searchOpenAlex(sResolvedName);  pause()

    print("    Gutendex (Project Gutenberg PDFs)...")
    lGutenberg = searchGutendex(sResolvedName);  pause()

    # ── Build and open report ──────────────────────────────────────────────
    print("  Building report...")
    sHtml = buildReport(
        sQuery, sResolvedName,
        sWikiTitle, sWikiDescription, sWikiExtract,
        sThumbnail, sWikiUrl,
        lOpenSearchResults, lSections, lCategories,
        bWikiFound,
        lFacts, dRaw, sEntityType,
        dDdg, lBooks, lArxiv, lArchive, lOaDocs, lGutenberg
    )

    sOutFile = os.path.join(os.getcwd(), sanitizeFilename(sQuery) + c_sOutputExt)
    with open(sOutFile, "w", encoding="utf-8") as f:
        f.write(sHtml)
    openReport(sOutFile)


def getWikipediaTitleFromWikidataEntity(dEntity):
    return dEntity.get("sitelinks", {}).get("enwiki", {}).get("title", "")


main()
