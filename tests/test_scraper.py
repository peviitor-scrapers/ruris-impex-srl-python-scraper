import sys
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import scraper  # noqa: E402


PAGE = """<!doctype html><html><body><section class="bb white pp manuals">
<h2>Cariere</h2><div class="row"><div class="col-md-12 desc">
<p><b data-olk-copy-source="MessageBody">Cariere la RURIS</b><br />&Icirc;ți dorești să faci parte dintr-o echipă care dezvoltă utilaje?</p>
<p>Căutăm colegi noi. Mai jos găsești pozițiile disponibile.</p>
<p><br /><b>Sudor MIG/MAG</b><br /><b>Departament:</b> Producție | <b>Locație:</b> Craiova | <b>Posturi disponibile:</b> 1<br /><b>Responsabilități</b></p>
<ul><li>Execută lucrări de sudură MIG/MAG conform documentației tehnice</li></ul>
<p><b>Vopsitor</b><br /><b>Departament:</b> Producție | <b>Locație:</b> Craiova | <b>Posturi disponibile:</b> 2<br /><b>Responsabilități</b></p>
<ul><li>Prepară vopselele și grundurile conform rețetelor</li></ul>
<p><b><br /></b><br /><b>Consilier V&acirc;nzări Magazin</b><br /><b>Departament:</b> Comercial | <b>Locații:</b> Sibiu (1 post), Oradea (2 posturi)<br /><b>Responsabilități</b></p>
<ul><li>Promovează și vinde produsele RURIS &icirc;n magazin</li></ul>
<p><b>Agent V&acirc;nzări</b><br /><b>Departament:</b> Comercial | <b>Locații:</b> Constanța, Buzău, Bacău, Sibiu, Timișoara<br /><b>Responsabilități</b></p>
<ul><li>Identifică și atrage clienți noi &icirc;n zona alocată</li></ul>
<p>Dacă vrei să faci parte din echipa RURIS, trimite CV-ul la <a href="mailto:cariere@ruris.ro">cariere@ruris.ro</a> sau la <a href="tel:+40735152691">0735 152 691</a>.</p>
</div></div></section></body></html>"""


class TestCleanup(unittest.TestCase):
    def test_clean_text_decodes_entities(self):
        self.assertEqual(scraper.clean_text("<b>Consilier V&acirc;nz&acirc;ri</b>"),
                         "Consilier Vânzâri")

    def test_strip_accents(self):
        self.assertEqual(scraper.strip_accents("Timișoara"), "Timisoara")

    def test_slugify(self):
        self.assertEqual(scraper.slugify("Sudor MIG/MAG"), "sudor-mig-mag")

    def test_normalize_locality(self):
        self.assertEqual(scraper.normalize_locality("Constanta"), "Constanța")
        self.assertEqual(scraper.normalize_locality("Buzau"), "Buzău")

    def test_parse_localities_drops_counts(self):
        self.assertEqual(scraper.parse_localities("Sibiu (1 post), Oradea (2 posturi)"),
                         ["Sibiu", "Oradea"])


class TestParseJobs(unittest.TestCase):
    def setUp(self):
        self.jobs = scraper.parse_jobs(PAGE)

    def test_count(self):
        self.assertEqual(len(self.jobs), 4)

    def test_titles(self):
        self.assertEqual([j["title"] for j in self.jobs], [
            "Sudor MIG/MAG", "Vopsitor", "Consilier Vânzări Magazin", "Agent Vânzări"])

    def test_single_location(self):
        self.assertEqual(self.jobs[0]["location"], ["Craiova"])
        self.assertEqual(self.jobs[1]["location"], ["Craiova"])

    def test_two_locations(self):
        self.assertEqual(self.jobs[2]["location"], ["Sibiu", "Oradea"])

    def test_five_locations_with_diacritics(self):
        self.assertEqual(self.jobs[3]["location"],
                         ["Constanța", "Buzău", "Bacău", "Sibiu", "Timișoara"])

    def test_stable_anchor_urls(self):
        self.assertEqual(self.jobs[0]["url"],
                         "https://www.ruris.ro/cariere/#sudor-mig-mag")
        self.assertEqual(len({j["url"] for j in self.jobs}), 4)

    def test_description_has_responsibilities(self):
        self.assertIn("sudură MIG/MAG", self.jobs[0]["description"])

    def test_no_personal_data_in_descriptions(self):
        for job in self.jobs:
            self.assertNotIn("@", job["description"])
            self.assertNotIn("0735", job["description"])
            self.assertNotIn("0732", job["description"])

    def test_no_intro_as_job(self):
        self.assertFalse(any("Cariere la RURIS" in j["title"] for j in self.jobs))

    def test_empty_page(self):
        self.assertEqual(scraper.parse_jobs("<html><body></body></html>"), [])

    def test_no_jobs_without_locality(self):
        page = PAGE.replace("<b>Locație:</b> Craiova", "<b>Locație:</b> ")
        self.assertEqual(len(scraper.parse_jobs(page)), 2)


class TestValidation(unittest.TestCase):
    def setUp(self):
        self.job = scraper.parse_jobs(PAGE)[0]

    def test_valid_job(self):
        self.assertEqual(scraper.validate(self.job), [])

    def test_missing_title(self):
        bad = dict(self.job, title="")
        self.assertIn("titlu lipsă", scraper.validate(bad))

    def test_bad_url(self):
        bad = dict(self.job, url="https://alta-firma.ro/job")
        self.assertTrue(any("URL" in e for e in scraper.validate(bad)))

    def test_email_in_description_rejected(self):
        bad = dict(self.job, description="Scrie la cariere@ruris.ro")
        self.assertTrue(any("contact" in e for e in scraper.validate(bad)))

    def test_phone_in_description_rejected(self):
        bad = dict(self.job, description="Sună la 0735 152 691")
        self.assertTrue(any("contact" in e for e in scraper.validate(bad)))


class TestFreshness(unittest.TestCase):
    def test_today_is_fresh(self):
        self.assertTrue(scraper.is_fresh(date(2026, 11, 29)))

    def test_exactly_180_days(self):
        self.assertTrue(scraper.is_fresh(scraper.FRESH_FROM + timedelta(days=180)))

    def test_181_days_is_stale(self):
        self.assertFalse(scraper.is_fresh(scraper.FRESH_FROM + timedelta(days=181)))

    def test_before_first_sighting(self):
        self.assertFalse(scraper.is_fresh(date(2026, 9, 8)))


class TestPeviitor(unittest.TestCase):
    def test_anti_duplicate_endpoint_uses_cif(self):
        self.assertIn("cif=5045437", scraper.PEVIITOR_SEARCH_URL)

    def test_existing_urls_404_means_empty(self):
        err = urllib.error.HTTPError(scraper.PEVIITOR_SEARCH_URL, 404, "Not Found", {}, None)
        with patch.object(scraper, "fetch_text", side_effect=err):
            self.assertEqual(scraper.existing_urls(), set())

    def test_existing_urls_reads_docs(self):
        raw = '{"response":{"docs":[{"url":"https://www.ruris.ro/cariere/#vopsitor"}]}}'
        with patch.object(scraper, "fetch_text", return_value=raw):
            self.assertEqual(scraper.existing_urls(),
                             {"https://www.ruris.ro/cariere/#vopsitor"})

    def test_build_job_fields(self):
        built = scraper.build_job(scraper.parse_jobs(PAGE)[0], "2026-11-29T06:00:00Z")
        self.assertEqual(built["company"], "RURIS IMPEX SRL")
        self.assertEqual(built["cif"], "5045437")
        self.assertEqual(built["location"], ["Craiova"])
        self.assertEqual(built["date"], "2026-11-29T06:00:00Z")
        self.assertEqual(built["status"], "scraped")
        self.assertEqual(built["workmode"], "on-site")

    def test_build_job_has_no_personal_data(self):
        built = scraper.build_job(scraper.parse_jobs(PAGE)[3])
        for key in ("email", "phone", "cv", "person", "contact", "description"):
            self.assertNotIn(key, built)

    def test_retryable_statuses_include_403(self):
        self.assertIn(403, scraper.RETRYABLE)


if __name__ == "__main__":
    unittest.main()
