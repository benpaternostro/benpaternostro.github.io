from html.parser import HTMLParser
from pathlib import Path
import html
import json
import re
import struct
import subprocess
import sys
import tempfile
import tomllib
import unittest
from xml.etree import ElementTree
import zipfile


ROOT = Path(__file__).resolve().parents[1]
_BUILD_DIRECTORY = None
_BUILT_SITE = None
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def month_stamp(date: str) -> int | None:
    """Months since year 0 for a date written like 'Sep 2026', else None."""
    match = re.fullmatch(r"([A-Z][a-z]{2}) (\d{4})", date)
    if not match or match.group(1) not in MONTHS:
        return None
    return int(match.group(2)) * 12 + MONTHS.index(match.group(1))


def built_site() -> Path:
    global _BUILD_DIRECTORY, _BUILT_SITE
    if _BUILT_SITE is None:
        _BUILD_DIRECTORY = tempfile.TemporaryDirectory(prefix="portfolio-site-")
        _BUILT_SITE = Path(_BUILD_DIRECTORY.name)
        result = subprocess.run(
            ["zola", "build", "--output-dir", str(_BUILT_SITE), "--force"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise AssertionError(
                f"Zola build failed:\n{result.stdout}\n{result.stderr}"
            )
    return _BUILT_SITE


class Document(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.ids: set[str] = set()
        self.links: list[str] = []
        self.text_parts: list[str] = []
        self.years: list[str] = []
        self.images: list[str] = []
        self.feed(html)

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        values = dict(attrs)
        if values.get("id"):
            self.ids.add(values["id"])
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
        if tag == "time" and len(values.get("datetime") or "") == 4:
            self.years.append(values["datetime"])
        if tag == "img" and values.get("src"):
            self.images.append(values["src"])

    def handle_data(self, data: str) -> None:
        self.text_parts.append(data)

    @property
    def text(self) -> str:
        return " ".join(self.text_parts)


class ResumeDataContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with (ROOT / "data/resume.toml").open("rb") as source:
            cls.resume = tomllib.load(source)

    def test_introduction_is_plain_and_concise(self) -> None:
        basics = self.resume["basics"]
        self.assertEqual("Software engineer in Sydney, working at **Octet**.", basics.get("short_bio", ""))
        self.assertTrue(basics["summary"].startswith("Software engineer with 10 years"))

    def test_resume_stays_within_two_page_budget(self) -> None:
        highlights = [h for item in self.resume["experience"] for h in item.get("highlights", [])]
        self.assertLessEqual(len(highlights), 19)
        for bullet in highlights:
            self.assertLessEqual(len(bullet.split()), 28, bullet)

    def test_current_role_leads_the_experience_list(self) -> None:
        current = self.resume["experience"][0]
        self.assertEqual("Present", current["end_date"])

    def test_experience_dates_are_valid_and_newest_first(self) -> None:
        previous_start = None
        for item in self.resume["experience"]:
            start = month_stamp(item["start_date"])
            self.assertIsNotNone(start, f'{item["role"]}: start_date {item["start_date"]!r}')
            if item["end_date"] != "Present":
                end = month_stamp(item["end_date"])
                self.assertIsNotNone(end, f'{item["role"]}: end_date {item["end_date"]!r}')
                self.assertLessEqual(start, end, item["role"])
            if previous_start is not None:
                self.assertLessEqual(start, previous_start, "roles run newest first")
            previous_start = start


class BuiltSiteContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        site = built_site()
        cls.home_html = (site / "index.html").read_text()
        cls.print_html = (site / "resume/index.html").read_text()
        cls.old_print_html = (site / "resume/print/index.html").read_text()
        cls.not_found_html = (site / "404.html").read_text()
        cls.home = Document(cls.home_html)
        cls.print_document = Document(cls.print_html)

    def test_homepage_has_minimal_identity_and_links(self) -> None:
        self.assertIn("Ben Paternostro", self.home.text)
        self.assertIn("Software engineer in Sydney, working at Octet.", self.home_html)
        self.assertNotIn("**", self.home_html)
        self.assertEqual(
            [
                "#main",
                "https://benpaternostro.com/resume/",
                "mailto:contact@benpaternostro.com",
                "https://www.linkedin.com/in/benpaternostro",
            ],
            self.home.links,
        )
        self.assertNotIn("fishmore", self.home_html.lower())
        self.assertNotIn("angla.xyz", self.home_html.lower())
        self.assertNotIn("github.com", self.home_html.lower())
        self.assertNotIn("/writing/", self.home_html.lower())

    def test_writing_and_pinned_repo_sections_are_removed(self) -> None:
        site = built_site()
        self.assertFalse((site / "writing").exists())
        self.assertFalse((ROOT / "content/writing").exists())
        self.assertFalse((ROOT / "data/pinned.json").exists())
        self.assertFalse((ROOT / "scripts/fetch_pins.py").exists())

    def test_homepage_lists_seven_companies_with_their_years(self) -> None:
        self.assertEqual(["2026", "2025", "2024", "2023", "2020", "2019", "2016"], self.home.years)
        rows = [
            [" ".join(html.unescape(re.sub(r"<[^>]+>", "", cell)).split()) for cell in re.findall(r'<span class="[a-z]+">(.*?)</span>', row, re.S)]
            for row in re.findall(r"<li>(.*?)</li>", self.home_html, re.S)
        ]
        self.assertEqual(
            [
                ["Octet", "2026 to now"],
                ["Greenstone", "2025 to 2026"],
                ["Simpology", "2024 to 2025"],
                ["DroneShield", "2023 to 2024"],
                ["Rokt", "2020 to 2023"],
                ["Prospa", "2019 to 2020"],
                ["Medical Director", "2016 to 2019"],
            ],
            rows,
        )

    def test_homepage_says_what_he_does_in_the_words_of_the_summary(self) -> None:
        basics = tomllib.loads((ROOT / "data/resume.toml").read_text())["basics"]
        focus = basics["focus"]
        self.assertIn(f'<p class="focus">{focus}</p>', self.home_html)
        self.assertIn(focus[0].lower() + focus[1:].rstrip("."), basics["summary"])

    def test_homepage_ships_zero_javascript_and_no_em_dashes(self) -> None:
        self.assertNotIn("\u2014", self.home_html)
        self.assertNotIn("&mdash;", self.home_html)
        scripts = re.findall(r"<script\b[^>]*>", self.home_html)
        self.assertEqual(['<script type="application/ld+json">'], scripts)

    def test_link_preview_metadata_is_published(self) -> None:
        self.assertIn('property="og:title"', self.home_html)
        self.assertIn(
            'property="og:image" content="https://benpaternostro.com/og.png"',
            self.home_html,
        )
        self.assertIn('name="twitter:card" content="summary_large_image"', self.home_html)
        image = (built_site() / "og.png").read_bytes()
        self.assertEqual(b"\x89PNG\r\n\x1a\n", image[:8])
        self.assertEqual((1200, 630), struct.unpack_from(">II", image, 16))
        self.assertLess(len(image), 300_000)

    def test_person_structured_data_is_valid_json(self) -> None:
        match = re.search(
            r'<script type="application/ld\+json">(.*?)</script>',
            self.home_html,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        person = json.loads(match.group(1))
        self.assertEqual("Person", person["@type"])
        self.assertEqual("Ben Paternostro", person["name"])
        self.assertEqual("https://benpaternostro.com", person["url"])
        self.assertEqual("Octet", person["worksFor"]["name"])
        self.assertEqual("AI Software Engineer", person["jobTitle"])
        self.assertEqual(["https://www.linkedin.com/in/benpaternostro"], person["sameAs"])

    def test_every_fragment_link_resolves(self) -> None:
        for link in self.home.links:
            if link.startswith("#"):
                self.assertIn(link[1:], self.home.ids)

    def test_homepage_has_zero_images(self) -> None:
        self.assertEqual([], self.home.images)

    def test_print_resume_keeps_every_role_and_highlight(self) -> None:
        with (ROOT / "data/resume.toml").open("rb") as source:
            resume = tomllib.load(source)
        self.assertNotIn("<script", self.print_html)
        for item in resume["experience"]:
            self.assertIn(item["role"], self.print_document.text)
            self.assertIn(item["company"], self.print_document.text)
        # Multi-role employers group under one company header with their total span
        for company, span in (
            ("Greenstone Financial Services", "Mar 2025 - Aug 2026"),
            ("Rokt", "Feb 2020 - Sep 2023"),
            ("Medical Director", "Apr 2016 - Apr 2019"),
        ):
            self.assertIn(span, self.print_document.text)
            self.assertEqual(1, self.print_html.count(f"<h3>{company}</h3>"))

    def test_old_print_address_redirects_to_the_resume(self) -> None:
        self.assertIn("https://benpaternostro.com/resume/", self.old_print_html)
        self.assertIn('<meta http-equiv="refresh" content="0; url=https://benpaternostro.com/resume/" />', self.old_print_html)
        self.assertIn('<link rel="canonical" href="https://benpaternostro.com/resume/" />', self.old_print_html)
        # Links already shared show his name in chat previews, and work without scripts
        self.assertIn("<title>Ben Paternostro, résumé</title>", self.old_print_html)
        self.assertNotIn("<script", self.old_print_html)

    def test_resume_pdf_is_published_and_matches_the_page(self) -> None:
        pdf = (built_site() / "resume/Ben-Paternostro-Resume.pdf").read_bytes()
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(
            "https://benpaternostro.com/resume/Ben-Paternostro-Resume.pdf",
            self.print_document.links,
        )
        result = subprocess.run(
            [sys.executable, "scripts/build_resume_pdf.py", "--check"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(0, result.returncode, result.stderr)

    def test_resume_page_speaks_to_the_reader(self) -> None:
        self.assertNotIn("ATS", self.print_document.text)
        self.assertNotIn("application portals", self.print_document.text)

    def test_print_resume_is_ats_friendly_and_links_docx(self) -> None:
        self.assertNotIn("\u2014", self.print_html)
        self.assertNotIn("&mdash;", self.print_html)
        self.assertNotIn("<table", self.print_html)
        self.assertNotIn("<img", self.print_html)
        for heading in ("Work Experience", "Skills", "Education"):
            self.assertIn(heading, self.print_document.text)
        self.assertLess(
            self.print_html.index("<h2>Work Experience</h2>"),
            self.print_html.index("<h2>Skills</h2>"),
        )
        self.assertNotIn("<h2>Projects</h2>", self.print_html)
        self.assertNotIn("Honours & Awards", self.print_document.text)
        self.assertNotIn("Selected Projects", self.print_document.text)
        self.assertNotIn("Honors & Awards", self.print_document.text)
        self.assertNotIn("fishmore", self.print_html.lower())
        self.assertNotIn("github.com", self.print_html.lower())
        self.assertNotIn("/writing/", self.print_html.lower())
        self.assertIn("linkedin.com/in/benpaternostro", self.print_document.text)
        self.assertIn('<span class="dates">2015</span>', self.print_html)
        self.assertNotIn("2015 - 2015", self.print_document.text)
        self.assertNotIn("2015\u20132015", self.print_document.text)
        self.assertIn(
            "https://benpaternostro.com/resume/Ben-Paternostro-Resume.docx",
            self.print_document.links,
        )
        for keyword in ("CI/CD", "GitHub", "REST APIs", "OpenAPI", "LaunchDarkly", "Storybook", "Pact", "k6"):
            self.assertIn(keyword, self.print_document.text)
        self.assertNotIn("Spanish", self.print_document.text)

    def test_custom_404_page_is_built(self) -> None:
        self.assertIn("Page not found", self.not_found_html)
        self.assertIn("https://benpaternostro.com/", self.not_found_html)


class FontDeliveryContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.site = built_site()
        cls.home_html = (cls.site / "index.html").read_text()
        cls.print_html = (cls.site / "resume/index.html").read_text()
        cls.styles = (cls.site / "styles.css").read_text()

    def test_one_font_is_shipped_and_preloaded_on_both_pages(self) -> None:
        shipped = sorted(font.name for font in (self.site / "fonts").glob("*.woff2"))
        self.assertEqual(["literata-var.woff2"], shipped)
        asset = self.site / "fonts/literata-var.woff2"
        self.assertEqual(b"wOF2", asset.read_bytes()[:4])
        self.assertLess(asset.stat().st_size, 60_000)
        self.assertTrue((self.site / "fonts/literata-LICENSE.txt").is_file())
        self.assertIn('url("fonts/literata-var.woff2")', self.styles)
        for html in (self.home_html, self.print_html):
            self.assertIn(
                'rel="preload" href="https://benpaternostro.com/fonts/literata-var.woff2" as="font"',
                " ".join(html.split()),
            )


class FaviconDeliveryContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.site = built_site()
        cls.home_html = (cls.site / "index.html").read_text()

    def test_ico_fallback_precedes_the_scalable_svg_favicon(self) -> None:
        self.assertRegex(
            self.home_html,
            r'rel="icon" href="https://benpaternostro\.com/favicon\.ico\?h=[0-9a-f]+" sizes="16x16 32x32"',
        )
        self.assertRegex(
            self.home_html,
            r'rel="icon" type="image/svg\+xml" href="https://benpaternostro\.com/favicon\.svg\?h=[0-9a-f]+" sizes="any"',
        )
        self.assertRegex(
            self.home_html,
            r'rel="apple-touch-icon" href="https://benpaternostro\.com/apple-touch-icon\.png\?h=[0-9a-f]+" sizes="180x180"',
        )
        self.assertLess(
            self.home_html.index("favicon.ico"),
            self.home_html.index("favicon.svg"),
        )

    def test_svg_favicon_is_a_white_b_on_ink(self) -> None:
        svg = self.site / "favicon.svg"
        self.assertTrue(svg.is_file())
        root = ElementTree.parse(svg).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        self.assertEqual("0 0 32 32", root.attrib.get("viewBox"))
        self.assertEqual([f"{ns}rect", f"{ns}path"], [child.tag for child in root])
        rect, path = root
        self.assertEqual({"width": "32", "height": "32", "fill": "#111111"}, rect.attrib)
        self.assertEqual("#FFFFFF", path.attrib.get("fill"))
        touch = (self.site / "apple-touch-icon.png").read_bytes()
        self.assertEqual(b"\x89PNG\r\n\x1a\n", touch[:8])
        self.assertEqual((180, 180), struct.unpack_from(">II", touch, 16))

    def test_ico_fallback_contains_16_and_32_pixel_png_frames(self) -> None:
        ico = self.site / "favicon.ico"
        self.assertTrue(ico.is_file())
        data = ico.read_bytes()
        self.assertEqual((0, 1, 2), struct.unpack_from("<HHH", data))


class LookContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.styles = (ROOT / "static/styles.css").read_text()
        cls.home_html = (built_site() / "index.html").read_text()

    def test_page_is_white_and_ink(self) -> None:
        self.assertIn("color-scheme: only light", self.styles)
        self.assertNotIn("prefers-color-scheme", self.styles)
        self.assertEqual({"#ffffff", "#111111", "#595956"}, set(re.findall(r"#[0-9a-f]{6}\b", self.styles)))
        self.assertIn('<meta name="theme-color" content="#ffffff" />', self.home_html)
        self.assertNotIn("localStorage", self.home_html)

    def test_only_the_name_is_larger_and_there_are_no_rules(self) -> None:
        screen = self.styles[: self.styles.index("@media print")]
        sized = re.findall(r"([a-z0-9.:,\s-]+)\{[^{}]*font-size:", screen)
        self.assertEqual({"body", "h1"}, {selector.strip() for selector in sized})
        self.assertNotRegex(self.styles, r"\bborder(-[a-z]+)?:")


class ResumeDocxContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with (ROOT / "data/resume.toml").open("rb") as source:
            cls.resume = tomllib.load(source)
        cls.docx_path = built_site() / "resume/Ben-Paternostro-Resume.docx"
        cls.static_docx = ROOT / "static/resume/Ben-Paternostro-Resume.docx"

    def test_docx_is_built_fresh_and_published(self) -> None:
        sys.path.insert(0, str(ROOT / "scripts"))
        import build_resume_docx

        expected = build_resume_docx.build_docx_bytes(self.resume)
        self.assertTrue(self.static_docx.is_file())
        self.assertTrue(self.docx_path.is_file())
        self.assertEqual(expected, self.static_docx.read_bytes())
        self.assertEqual(expected, self.docx_path.read_bytes())

    def test_docx_ooxml_is_valid_single_column_and_complete(self) -> None:
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
        with zipfile.ZipFile(self.docx_path) as archive:
            names = set(archive.namelist())
            for required in (
                "[Content_Types].xml",
                "_rels/.rels",
                "word/document.xml",
                "word/styles.xml",
                "word/numbering.xml",
                "word/_rels/document.xml.rels",
            ):
                self.assertIn(required, names)
            for name in names:
                self.assertFalse(name.startswith("word/header"), name)
                self.assertFalse(name.startswith("word/footer"), name)
                if name.endswith(".xml") or name.endswith(".rels"):
                    ElementTree.fromstring(archive.read(name))

            doc = ElementTree.fromstring(archive.read("word/document.xml"))
            rels = ElementTree.fromstring(archive.read("word/_rels/document.xml.rels"))

        # Single-column, no tables or drawings
        self.assertEqual([], doc.findall(f".//{w}tbl"))
        self.assertEqual([], doc.findall(f".//{w}drawing"))
        self.assertEqual([], doc.findall(f".//{w}pict"))
        cols = doc.find(f".//{w}cols")
        self.assertIsNotNone(cols)
        self.assertEqual("1", cols.attrib.get(f"{w}num"))

        # Every hyperlink relationship id resolves to an external link
        rel_ids = {
            rel.attrib["Id"]: rel.attrib
            for rel in rels
            if rel.attrib.get("TargetMode") == "External"
        }
        hyperlinks = doc.findall(f".//{w}hyperlink")
        self.assertEqual(3, len(hyperlinks))
        for link in hyperlinks:
            rid = link.attrib.get(f"{r}id")
            self.assertIn(rid, rel_ids)

        # Plain-text extraction matches every key field with zero em dashes
        paragraphs = []
        for p in doc.findall(f".//{w}p"):
            parts = []
            for run in p.findall(f".//{w}r"):
                for node in run:
                    if node.tag == f"{w}t" and node.text:
                        parts.append(node.text)
                    elif node.tag == f"{w}tab":
                        parts.append("\t")
            paragraphs.append("".join(parts))
        full_text = "\n".join(paragraphs)
        self.assertNotIn("\u2014", full_text)
        for expected in (
            self.resume["basics"]["name"],
            self.resume["basics"]["headline"],
            self.resume["basics"]["email"],
            "benpaternostro.com",
            "linkedin.com/in/benpaternostro",
            "Work Experience",
            "Skills",
            "Education",
            "(2015)",
        ):
            self.assertIn(expected, full_text)
        self.assertNotIn("Projects", full_text)
        self.assertNotIn("Honours & Awards", full_text)
        self.assertNotIn("fishmore", full_text.lower())
        self.assertNotIn("github.com", full_text.lower())
        self.assertNotIn("/writing/", full_text.lower())
        self.assertLess(full_text.index("Work Experience"), full_text.index("Skills"))
        for skill in self.resume["skills"]:
            self.assertIn(skill["name"], full_text)
            for kw in skill["keywords"]:
                self.assertIn(kw, full_text)
        for item in self.resume["experience"]:
            self.assertIn(item["role"], full_text)
            self.assertIn(item["company"], full_text)
            self.assertIn(f"{item['start_date']} - {item['end_date']}", full_text)
            for highlight in item.get("highlights", []):
                self.assertIn(highlight, full_text)

        # <w:t>-only ATS parsers drop <w:tab/>; confirm zero glued headers and grouped spans
        wt_only_lines = [
            "".join(node.text or "" for node in p.findall(f".//{w}t"))
            for p in doc.findall(f".//{w}p")
        ]
        wt_only_text = "\n".join(wt_only_lines)
        self.assertLessEqual(len(wt_only_text.split()), 750)
        for expected_line in (
            "AI Software Engineer, Octet Sep 2026 - Present",
            "Greenstone Financial Services Mar 2025 - Aug 2026",
            "Senior Software Engineer Mar 2026 - Aug 2026",
            "Senior Software QA Engineer Mar 2025 - Feb 2026",
            "Rokt Feb 2020 - Sep 2023",
            "Senior Site Reliability Engineer Feb 2023 - Sep 2023",
            "Medical Director Apr 2016 - Apr 2019",
        ):
            self.assertIn(expected_line, wt_only_lines)
        for glued in ("OctetSep", "ServicesMar", "RoktFeb", "DirectorApr", "EngineerMar", "EngineerFeb"):
            self.assertNotIn(glued, wt_only_text)


if __name__ == "__main__":
    unittest.main()
