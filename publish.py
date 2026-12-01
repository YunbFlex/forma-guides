#!/usr/bin/env python3
"""Builds public/edition.json for Forma's Guides from openly reusable sources.

Each item carries sentences copied word for word from its source, with attribution and a licence. Nothing here is written
by AI: Forma writes the readable guide on the person's own device from these sentences. Nothing about any reader is used.

Sources: MedlinePlus health topics (U.S. National Library of Medicine, public domain) and PubMed Central reviews under CC BY that a
person chose. Every run re-reads each source and re-checks its wording, licence and retraction status.
Standard library only. Exits non-zero, leaving the published edition alone, if too few items pass the checks.
"""
import datetime as dt, hashlib, html, json, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).parent
PUBLIC, HISTORY = ROOT / "public" / "edition.json", ROOT / "history.json"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
CC_BY = re.compile(r"^https?://creativecommons\.org/licenses/by/(\d\.\d)/?$")
PILLARS = ["mentalHealth", "relationships", "personalGrowth", "spiritualGrowth"]
MOTIFS = {"mentalHealth": "horizon", "relationships": "arcs", "personalGrowth": "steps", "spiritualGrowth": "dawn"}

# Subjects that need a clinician's framing or a narrower audience than a general reading room.
SENSITIVE = re.compile(r"suicid|self-?harm|overdos|abuse|assault|violen|trauma|cancer|oncolog|tumou?r|pregnan|postpartum|perinatal|"
    r"infertil|hiv|aids\b|dementia|alzheim|psychos|psychot|schizo|bipolar|eating disorder|anorexi|bulimi|autis|adhd|addict|"
    r"substance|opioid|alcohol|cannabis|smok|drug|psychedelic|psilocybin|ketamine|medicat|antidepress|dialysis|kidney|stroke|"
    r"surg|palliative|terminal|dying|covid|pandemic|military|veteran|prison|refugee|lgbt|transgender|obes|weight loss|diet|"
    r"fasting|diabet|chronic pain|fibromyal|epilep|cardiac|heart failure", re.I)
# Reviews about one group read oddly as advice for everyone.
NARROW = re.compile(r"\b(patients?|nurs\w*|physicians?|doctors?|clinicians?|health ?care|healthcare|medical|hospital|students?|universit\w*|"
    r"college|school\w*|teachers?|child\w*|adolescen\w*|youth|teen\w*|infants?|workers?|workplace|employees?|athlet\w*|sports?|older|elderly|aged|"
    r"midwi\w*|mothers?|women|men|parents?|chinese|iranian|african|indian|arab|korean|japanese|robots?|digital|app|apps|online|virtual|"
    r"ai|chatgpt|machine|network|protocol|scale|questionnaire|psychometric|validation|measur\w*|instrument|neural|fmri|eeg|brain|"
    r"cortisol|biomarkers?|rats?|mice|pain|internet|mobile|phone|smartphone|fatigue|burnout|neuro\w*|imaging|clinical|care|young adults?|"
    r"sheep|cattle|animals?|livestock|sensors?|performers?|disabilit\w*|multi-sample|self-rated|quality of life|relations? among|"
    r"disorders?|illness|disease|symptoms?|syndrome|problematic|soldiers?|police|couples therapy|games?|gaming|media|technology|virtual|vr|"
    r"physiolog\w*|immune|inflammat\w*|blood|heart rate|cognitive function|personality traits?|economic|organi[sz]ation\w*|leaders?\w*|team\w*|"
    r"cross-cultural|religiosity scale|academic|learning|education\w*|training load|performance|marital satisfaction scale|intensive|emergency|rehabilitation|consumer|tourism|market\w*|brand|language|foreign|bibliometric|comment|reply|erratum|correction|corrigendum)\b", re.I)

class Skip(Exception):
    """This candidate doesn't qualify."""


class Unreachable(Skip):
    """The source couldn't be read, which says nothing about whether it still qualifies."""


def fetch(url, params=None, attempts=3):
    if params: url += "?" + urllib.parse.urlencode(params)
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "forma-guides/1.0"})
            with urllib.request.urlopen(request, timeout=40) as response:
                data = response.read(12_000_000)
            time.sleep(0.4)  # Stay under the sources' three requests a second.
            return data
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == attempts - 1: raise Unreachable(f"couldn't fetch: {error}")
            time.sleep(2 ** attempt)


def clean(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text))
    text = re.sub(r"\s+", " ", text.replace("\u2010", "-").replace("\u2011", "-")).strip()
    text = re.sub(r"\(\s+|\s+\)", lambda m: m.group(0).strip(), text)
    return re.sub(r"\s+([,.;:!?])", r"\1", text)


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z“\"])", clean(text))
    joined = []
    for part in parts:  # Put abbreviations such as "e.g." and "et al." back together.
        if joined and re.search(r"(?:\be\.g|\bi\.e|\bvs|\bet al|\bDr|\bapprox|\bU\.S)\.$", joined[-1]): joined[-1] += " " + part
        else: joined.append(part)
    return joined


# A sentence that leans on the one before it only makes sense if that one is here too.
LEANS = re.compile(r"^(Sometimes there|Some you|Nevertheless|Nonetheless|Our|It|They|Them|Their|This|That|These|Those|Such|Some have|He|She|But|And|Or|So|However|Moreover|Furthermore|Additionally|In addition|Further|Also|"
                   r"Instead|Thus|Therefore|Hence|Other|Others|Another|Both|For example|For instance|In fact|Interestingly|Notably|Cumulatively|In summary|Most of|"
                   r"The (results|findings|main|same|semi|current|extremely|link|effects?|association|present))\b")
REWORDED = re.compile(r"^(Moreover|Furthermore|Additionally|In addition|Interestingly|Notably|Cumulatively|In summary|The (results|findings|main|current))\b")


ADVICE = re.compile(r"(?=.{60})(Make|Build|Challenge|Mix|Show up|Find|Keep|Set|Practice|Take|Try|Stay|Talk|Spend|Go|Start|Learn to|Eat|Connect|Get enough|Ask) ")


def standing(candidates, keep):
    """Sentences that pass `keep`, dropping any that lean on a sentence that didn't."""
    facts, before = [], False
    for sentence in candidates:
        stands = not LEANS.match(sentence) or before or bool(REWORDED.match(sentence) and not re.search(r"\b(this|these|they|it|other)\b", sentence[:90]))
        before = keep(sentence) and stands
        if before: facts.append(sentence)
    return facts


def readable(sentence, low=45, high=320):
    return low <= len(sentence) <= high and sentence[-1] in ".!?" and sentence[0].isupper() and sentence.count("(") == sentence.count(")")


def slug(text): return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def item(identifier, pillar, title, teaser, facts, source, published, faith_only):
    facts = list(dict.fromkeys(facts))
    if len(facts) < 3: raise Skip("too few usable sentences")
    words = sum(len(f.split()) for f in facts)
    result = {"id": identifier, "pillar": pillar, "motif": MOTIFS[pillar], "title": title, "teaser": teaser,
              "readMinutes": max(2, round(words / 110)), "facts": facts, "source": source, "publishedAt": published}
    if faith_only: result["faithOnly"] = True
    return result


# MARK: MedlinePlus

def from_medlineplus(topic, pillar, faith_only, today):
    identifier = "src-mlp-" + slug(topic)
    data = fetch("https://wsearch.nlm.nih.gov/ws/query", {"db": "healthTopics", "term": f'title:"{topic}"', "retmax": 5})
    for document in ET.fromstring(data).iter("document"):
        fields = {c.get("name"): c.text or "" for c in document.findall("content")}
        if clean(fields.get("title", "")).lower() == topic.lower(): break
    else: raise Skip("no topic by that exact name")
    url = document.get("url", "")
    if not url.startswith("https://medlineplus.gov/"): raise Skip("unexpected address")
    body = html.unescape(fields.get("FullSummary", ""))
    # Paragraphs and "Doing this" list lines, in order. Headings are questions outside any tag, so they fall away.
    # List lines finish the line above them, so a sentence leaning on one that was dropped goes too.
    paragraphs = [inner for tag, inner in re.findall(r"<(p|li)>(.*?)</\1>", body, re.S) if tag == "p" or ADVICE.match(clean(inner))]
    facts = standing([s for inner in paragraphs for s in sentences(inner) if s], lambda s: readable(s) and not SENSITIVE.search(s)
        and not re.search(r"\b(provider|doctor|911|988|NIH|call|contact|disorders?|symptoms?|GAD)\b|:", s))[:9]
    return item(identifier, pillar, topic, facts[0] if facts else "", facts, {
        "kind": "healthTopic", "title": topic, "publisher": "MedlinePlus, National Library of Medicine", "url": url,
        "license": "Public domain", "credit": "Courtesy of MedlinePlus from the National Library of Medicine"}, today, faith_only)


# MARK: PubMed Central

def search_research(topic, year):
    term = (f'"{topic}"[Title] AND ("systematic review"[Title] OR "meta-analysis"[Title] OR "umbrella review"[Title]) '
            f'AND "cc by license"[filter] AND {year - 8}:{year}[pdat]')
    found = json.loads(fetch(EUTILS + "esearch.fcgi", {"db": "pmc", "term": term, "retmode": "json", "retmax": 60, "sort": "relevance"}))
    ids = found["esearchresult"].get("idlist", [])
    if not ids: return []
    # Titles come in one request, so whole articles are only read when the title already fits.
    summaries = json.loads(fetch(EUTILS + "esummary.fcgi", {"db": "pmc", "id": ",".join(ids), "retmode": "json"})).get("result", {})
    return [(i, clean(summaries[i].get("title", ""))) for i in ids if i in summaries]


def check_title(title):
    if not re.match(r"^[\w\s–—‘’‘“”:,;()?&/\-.]+$", title): raise Skip("unusual title")
    if SENSITIVE.search(title) or NARROW.search(title): raise Skip(f"outside the audience: {title[:70]}")
    headline(title)


def topic_pattern(topic): return re.compile(r"\b" + r"[\s-]+".join(re.escape(w[:-1] if len(w) > 5 else w) for w in re.split(r"[\s-]", topic)), re.I)


def is_retracted(pmid):
    found = json.loads(fetch(EUTILS + "esearch.fcgi", {"db": "pubmed", "term": f'{pmid}[uid] AND ("retracted publication"[pt] OR "expression of concern"[pt])', "retmode": "json"}))
    return found["esearchresult"]["count"] != "0"


def text_of(node): return clean(" ".join(node.itertext())) if node is not None else ""


def parse_article(xml):
    root = ET.fromstring(xml)
    article = root if root.tag == "article" else root.find(".//article")
    if article is None: raise Skip("no article")
    meta = article.find("front/article-meta")
    if meta is None: raise Skip("no metadata")
    if (article.get("article-type") or "") in ("retraction", "correction", "letter", "reply", "editorial"): raise Skip("not an article")
    for related in article.iter("related-article"):
        if "retract" in (related.get("related-article-type") or "") or "concern" in (related.get("related-article-type") or ""): raise Skip("retracted")
    licence = None
    for block in meta.iter("license"):
        links = [n.text or "" for n in block.iter() if n.tag.endswith("license_ref")]
        links += [v for n in block.iter() for k, v in n.attrib.items() if k.endswith("href")]
        commons = [l.strip() for l in links if "creativecommons.org/licenses/" in l]
        if commons and all(CC_BY.match(l) for l in commons): licence = commons[0].replace("http://", "https://")
        elif commons: raise Skip("licence isn't CC BY")
    if not licence: raise Skip("no CC BY licence")
    ids = {n.get("pub-id-type"): (n.text or "").strip() for n in meta.findall("article-id")}
    authors = [text_of(n.find("surname")) for n in meta.findall("contrib-group/contrib/name")]
    years = [int(y.text) for y in meta.findall("pub-date/year") if (y.text or "").isdigit()]
    abstract = next((a for a in meta.findall("abstract") if not a.get("abstract-type")), None)
    if abstract is None: raise Skip("no abstract")
    return {"title": text_of(meta.find("title-group/article-title")).rstrip("."), "journal": text_of(article.find("front/journal-meta/journal-title-group/journal-title")),
            "doi": ids.get("doi", ""), "pmid": ids.get("pmid", ""), "year": min(years) if years else None, "licence": licence,
            "authors": [a for a in authors if a], "abstract": " ".join("".join(p.itertext()) for p in abstract.iter("p"))}


LABEL = re.compile(r"^(Background|Introduction|Purpose|Methods?|Results?|Findings|Discussion|Conclusions?|Interpretation|Aims?|Objectives?)"
                   r"(\s*(/|and)\s*\w+)*\s*[:.]\s*", re.I)


def headline(title):
    """The paper's own title without its "a systematic review and meta-analysis" tail."""
    short = re.sub(r"[\s:.,–—-]*\b(an? |the )?((updated|three[\s-]level|multi[\s-]sample|comprehensive|semi|multilevel|brief|quantitative)[\s-]+)*(systematic|meta[\s-]?analy|umbrella|scoping).*$", "", title, flags=re.I).strip(" :.,")
    short = short if len(short) >= 18 else title
    if len(short) > 90: raise Skip(f"title too long: {title[:70]}")
    return short[0].upper() + short[1:]


def from_shelf(entry, pillar, today):
    """A paper a person reviewed. Its chosen sentences must still be in the live abstract, word for word."""
    identifier = "src-pmc-" + entry["pmcid"]
    found = parse_article(fetch(EUTILS + "efetch.fcgi", {"db": "pmc", "id": entry["pmcid"]}))
    if not (found["doi"] and found["pmid"] and found["authors"] and found["journal"] and found["year"]): raise Skip("incomplete attribution")
    live = [LABEL.sub("", s) for s in sentences(found["abstract"])]
    facts = []
    for opening in entry["openings"]:
        match = next((s for s in live if s.startswith(opening)), None)
        if match is None: raise Skip(f"the source no longer says: {opening}")
        facts.append(match)
    if is_retracted(found["pmid"]): raise Skip("retracted")
    return item(identifier, pillar, entry.get("title") or headline(found["title"]), facts[entry.get("teaser", 0)], facts, {
        "kind": "research", "title": found["title"], "publisher": found["journal"], "authors": found["authors"][0] + (" et al." if len(found["authors"]) > 1 else ""),
        "year": found["year"], "url": "https://doi.org/" + found["doi"], "license": "CC BY " + CC_BY.match(found["licence"]).group(1),
        "licenseURL": found["licence"]}, today, entry.get("faithOnly", False))


def candidates(config, year):
    """Papers worth a person's look. Nothing here reaches readers until it is added to sources.json."""
    known = {e["pmcid"] for shelf in config["pillars"].values() for e in shelf if "pmcid" in e} | set(config["declined"])
    for topic in config["watch"]:
        try: results = search_research(topic, year)
        except Skip: continue
        for pmcid, title in results:
            if pmcid in known or not topic_pattern(topic).search(title[:50]): continue
            try: check_title(title)
            except Skip: continue
            known.add(pmcid)
            print(f"- [{title}](https://pmc.ncbi.nlm.nih.gov/articles/PMC{pmcid}/) — watching “{topic}”")


# MARK: Edition

def validate(edition):
    """The same rules the app relies on, checked on the finished file."""
    assert edition["schemaVersion"] == 1 and edition["editionNumber"] >= 1 and edition["articles"], "edition shape"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", edition["publishedAt"]), "date"
    seen = set()
    for entry in edition["items"]:
        assert entry["id"] not in seen and entry["id"].startswith("src-"), entry["id"]
        seen.add(entry["id"])
        assert entry["pillar"] in PILLARS and entry["motif"] == MOTIFS[entry["pillar"]], entry["id"]
        assert 3 <= len(entry["facts"]) <= 9 and all(20 <= len(f) <= 400 for f in entry["facts"]), entry["id"]
        assert not any(re.search(r"[<>]|&\w+;", f) for f in entry["facts"] + [entry["title"], entry["teaser"]]), entry["id"]
        assert entry["source"]["url"].startswith(("https://doi.org/", "https://medlineplus.gov/")), entry["id"]
        assert entry["source"]["license"].startswith(("CC BY ", "Public domain")) and entry["source"]["title"], entry["id"]
    assert len(json.dumps(edition).encode()) < 500_000, "size"


def build(today, previous, history, config):
    recent = {i for i, date in history.items() if (dt.date.fromisoformat(today) - dt.date.fromisoformat(date)).days < config["reuseAfterDays"]}
    week, published, before = dt.date.fromisoformat(today).toordinal() // 7, today + "T00:00:00Z", {i["id"]: i for i in (previous or {}).get("items", [])}
    same_week = previous is not None and dt.date.fromisoformat(previous["publishedAt"][:10]).toordinal() // 7 == week
    items = []
    for pillar in PILLARS:
        shelf, chosen = config["pillars"][pillar], []
        start = (week * config["perPillar"]) % len(shelf) if shelf else 0
        turn = shelf[start:] + shelf[:start]
        key = lambda e: "src-mlp-" + slug(e["medlineplus"]) if "medlineplus" in e else "src-pmc-" + e["pmcid"]
        # New weeks lead with what wasn't shown lately and fill in with last week's. Later runs in a week only re-check and refill.
        fresh, shown = [e for e in turn if key(e) not in recent], [e for e in turn if key(e) in recent and key(e) in before]
        for entry in shown + fresh if same_week else fresh + shown:
            if len(chosen) == config["perPillar"]: break
            identifier = key(entry)
            try:
                if "medlineplus" in entry: made = from_medlineplus(entry["medlineplus"], pillar, entry.get("faithOnly", False), published)
                else: made = from_shelf(entry, pillar, published)
                old = before.get(identifier)
                if old and {**old, "publishedAt": ""} == {**made, "publishedAt": ""}: made = old
                chosen.append(made)
                print(f"  {pillar}: {made['title']}")
            except Unreachable as reason:
                print(f"  {pillar}: {identifier} {reason}")
                if identifier in before: chosen.append(before[identifier])
            except (Skip, ET.ParseError, KeyError, ValueError) as reason:
                print(f"  {pillar}: {identifier} skipped: {reason}")
        items += chosen
    if len(items) < config["minimumItems"]: raise SystemExit(f"Only {len(items)} items passed the checks; keeping the published edition.")
    curated = json.loads((ROOT / "curated.json").read_text())
    number = max((previous or {}).get("editionNumber", 1), curated["editionNumber"]) + 1
    day = dt.date.fromisoformat(today)
    return {"schemaVersion": 1, "editionNumber": number, "label": f"Edition {number} · {day.strftime('%b')} {day.day}",
            "publishedAt": today + "T00:00:00Z", "pocketCards": curated["pocketCards"], "articles": curated["articles"], "items": items}


def main():
    if "--candidates" in sys.argv:
        return candidates(json.loads((ROOT / "sources.json").read_text()), dt.datetime.now(dt.timezone.utc).year)
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    previous = json.loads(PUBLIC.read_text()) if PUBLIC.exists() else None
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    edition = build(today, previous, history, json.loads((ROOT / "sources.json").read_text()))
    validate(edition)
    if previous and all(previous.get(k) == edition[k] for k in ("items", "articles", "pocketCards")):
        print("Nothing new."); return
    for entry in edition["items"]: history[entry["id"]] = today
    PUBLIC.parent.mkdir(exist_ok=True)
    PUBLIC.write_text(json.dumps(edition, ensure_ascii=False, indent=1) + "\n")
    HISTORY.write_text(json.dumps(history, indent=1, sort_keys=True) + "\n")
    print(f"Published {edition['label']} with {len(edition['items'])} items.")


if __name__ == "__main__": sys.exit(main())
