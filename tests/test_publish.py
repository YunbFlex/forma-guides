import copy, json, pathlib, sys, unittest
from unittest import mock
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import publish as p

TOPIC = """<nlmSearchResult><list><document url="https://medlineplus.gov/stress.html"><content name="title">&lt;span class="qt0"&gt;Stress&lt;/span&gt;</content>
<content name="FullSummary">&lt;h3&gt;What is stress?&lt;/h3&gt;&lt;p&gt;Stress is how your body responds to a challenge or a demand. If you think about suicide, call your doctor. They can help you work out what to do next.&lt;/p&gt;
&lt;p&gt;A little short-term stress can sometimes be helpful to people. It can push you to get your work done on time each day.&lt;/p&gt;&lt;p&gt;Long-term stress lasts for weeks, for months, or for longer.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Release growth hormone, which helps repair the body's muscle and tissue.&lt;/li&gt;&lt;/ul&gt;</content></document></list></nlmSearchResult>"""
ARTICLE = """<pmc-articleset><article article-type="review-article"><front><journal-meta><journal-title-group><journal-title>A Journal</journal-title></journal-title-group></journal-meta>
<article-meta><article-id pub-id-type="pmid">1</article-id><article-id pub-id-type="doi">10.1/x</article-id><title-group><article-title>Friendship and joy: a systematic review</article-title></title-group>
<contrib-group><contrib><name><surname>Ada</surname></name></contrib><contrib><name><surname>Bo</surname></name></contrib></contrib-group><pub-date><year>2024</year></pub-date>
<permissions><license><license_ref xmlns="http://www.niso.org/schemas/ali/1.0/">%s</license_ref></license></permissions>%s
<abstract><p>Background: Friendship has long been linked to joy in daily life. Friends who meet often report more joy than those who do not. Most studies were small, so caution is needed here.</p></abstract></article-meta></front></article></pmc-articleset>"""
BY = "https://creativecommons.org/licenses/by/4.0/"
ENTRY = {"pmcid": "9", "openings": ["Friendship has long", "Friends who meet", "Most studies were"], "teaser": 1}


def serve(article=None, retracted="0"):
    def fetch(url, params=None, attempts=3):
        if "wsearch" in url: return TOPIC.encode()
        if "efetch" in url: return (article or ARTICLE % (BY, "")).encode()
        return json.dumps({"esearchresult": {"count": retracted, "idlist": []}}).encode()
    return mock.patch.object(p, "fetch", fetch)


class PublishTests(unittest.TestCase):
    def test_topic_keeps_only_sentences_that_stand_alone(self):
        with serve(): item = p.from_medlineplus("Stress", "mentalHealth", False, "2026-12-01T00:00:00Z")
        self.assertEqual(item["facts"], ["Stress is how your body responds to a challenge or a demand.", "A little short-term stress can sometimes be helpful to people.",
                                         "It can push you to get your work done on time each day.", "Long-term stress lasts for weeks, for months, or for longer."])
        self.assertEqual(item["source"]["license"], "Public domain")

    def test_topic_must_match_by_name(self):
        with serve(), self.assertRaises(p.Skip): p.from_medlineplus("Stress at work", "mentalHealth", False, "x")

    def test_reviewed_paper_is_copied_word_for_word_with_attribution(self):
        with serve(): item = p.from_shelf(ENTRY, "relationships", "x")
        self.assertEqual(item["facts"][0], "Friendship has long been linked to joy in daily life.")
        self.assertEqual(item["title"], "Friendship and joy")
        self.assertEqual((item["source"]["authors"], item["source"]["license"], item["source"]["url"]), ("Ada et al.", "CC BY 4.0", "https://doi.org/10.1/x"))

    def test_paper_is_dropped_when_its_wording_changes(self):
        with serve(ARTICLE.replace("Friends who meet", "Companions who meet") % (BY, "")), self.assertRaises(p.Skip): p.from_shelf(ENTRY, "relationships", "x")

    def test_only_cc_by_is_reused(self):
        for licence in ("https://creativecommons.org/licenses/by-nc/4.0/", "https://creativecommons.org/licenses/by-nd/4.0/", "https://example.com/all-rights"):
            with serve(ARTICLE % (licence, "")), self.assertRaises(p.Skip): p.from_shelf(ENTRY, "relationships", "x")

    def test_retracted_papers_are_dropped(self):
        with serve(retracted="1"), self.assertRaises(p.Skip): p.from_shelf(ENTRY, "relationships", "x")
        with serve(ARTICLE % (BY, '<related-article related-article-type="retraction-forward"/>')), self.assertRaises(p.Skip): p.from_shelf(ENTRY, "relationships", "x")

    def test_candidates_leave_out_narrow_or_sensitive_titles(self):
        p.check_title("Gratitude and joy: a systematic review")
        for title in ("Gratitude in nursing students: a review", "Hope after suicide loss: a systematic review", "Rumination detection in sheep: a review"):
            with self.assertRaises(p.Skip): p.check_title(title)

    def config(self): return {"perPillar": 2, "minimumItems": 1, "reuseAfterDays": 28, "pillars": {k: [] for k in p.PILLARS} | {"relationships": [ENTRY]}}

    def test_quiet_sources_keep_the_published_items(self):
        with serve(): first = p.build("2026-12-01", None, {}, self.config())
        p.validate(first)
        self.assertEqual(first["editionNumber"], json.loads((p.ROOT / "curated.json").read_text())["editionNumber"] + 1)
        with mock.patch.object(p, "fetch", side_effect=p.Unreachable("offline")): second = p.build("2026-12-08", first, {"src-pmc-9": "2026-12-01"}, self.config())
        self.assertEqual(second["items"], first["items"])

    def test_a_second_run_in_the_same_week_changes_nothing(self):
        config = self.config() | {"perPillar": 1}
        config["pillars"]["relationships"] = [ENTRY, ENTRY | {"pmcid": "10"}]
        with serve():
            first = p.build("2026-12-01", None, {}, config)
            shown = {i["id"]: "2026-12-01" for i in first["items"]}
            self.assertEqual(p.build("2026-12-02", first, shown, config)["items"], first["items"])
            self.assertNotEqual(p.build("2026-12-09", first, shown, config)["items"][0]["id"], first["items"][0]["id"])

    def test_a_retracted_paper_never_stays_in_the_edition(self):
        with serve(): first = p.build("2026-12-01", None, {}, self.config())
        config = self.config() | {"minimumItems": 0}
        with serve(retracted="1"): self.assertEqual(p.build("2026-12-08", first, {}, config)["items"], [])

    def test_too_few_items_stops_the_run(self):
        with mock.patch.object(p, "fetch", side_effect=p.Unreachable("offline")), self.assertRaises(SystemExit): p.build("2026-12-01", None, {}, self.config())

    def test_validation_rejects_markup_and_other_licences(self):
        with serve(): edition = p.build("2026-12-01", None, {}, self.config())
        for change in (lambda i: i["facts"].__setitem__(0, "A fact with <b>markup</b> in it."), lambda i: i["source"].__setitem__("license", "CC BY-NC 4.0"), lambda i: i["source"].__setitem__("url", "http://example.com")):
            broken = copy.deepcopy(edition); change(broken["items"][0])
            with self.assertRaises(AssertionError): p.validate(broken)

    def test_sources_file_is_well_formed(self):
        config = json.loads((p.ROOT / "sources.json").read_text())
        self.assertEqual(list(config["pillars"]), p.PILLARS)
        entries = [e for shelf in config["pillars"].values() for e in shelf]
        self.assertEqual(len({e.get("pmcid") or e["medlineplus"] for e in entries}), len(entries))
        for entry in entries:
            if "pmcid" in entry: self.assertTrue(3 <= len(entry["openings"]) <= 9 and entry.get("teaser", 0) < len(entry["openings"]), entry)


if __name__ == "__main__": unittest.main()
