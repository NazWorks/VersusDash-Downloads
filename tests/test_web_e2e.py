"""Read-only browser smoke tests for the deployed NazWorks sites."""

import hashlib
import json
import os
import subprocess
import unittest
from urllib.parse import urljoin

STUDIO = "https://naz.works/"
MYTH = "https://myth.naz.works/"
BOOKS = "https://books.naz.works/"
DASH = "https://versusdash.naz.works/"
LEGACY_MYTH = "https://nazworks-far-orchard.fly.dev/"
OBSCURA = os.environ.get("OBSCURA_BIN", "obscura")


def browser_page(url):
    script = """JSON.stringify({
      url: location.href,
      heading: document.querySelector('h1')?.textContent.trim(),
      links: Array.from(document.querySelectorAll('a[href]'), link => link.href),
      choices: Array.from(document.querySelectorAll('.choices a[href]'), link => link.href),
      manifest: document.querySelector('link[rel="manifest"]')?.getAttribute("href")
    })"""
    result = subprocess.run(
        [OBSCURA, "fetch", url, "--eval", script],
        capture_output=True, text=True, timeout=35,
    )
    if result.returncode:
        raise AssertionError(f"Obscura failed for {url}: {result.stderr.strip()}")
    try:
        return json.loads(result.stdout)
    except ValueError as error:
        raise AssertionError(f"Invalid browser snapshot for {url}: {result.stdout!r}") from error


def http_get(url):
    # Curl checks the status and returns the bytes without following redirects.
    result = subprocess.check_output(
        ["curl", "--silent", "--show-error", "--fail", "--max-time", "30",
         "--write-out", "%{http_code}", url],
        timeout=35,
    )
    return int(result[-3:]), result[:-3]


class WebSmokeTests(unittest.TestCase):
    def test_studio_links_to_each_project(self):
        home = browser_page(STUDIO)
        self.assertEqual(home["heading"], "Games and stories.")
        for url, heading in ((MYTH, "Myth"), (BOOKS, "NazWorks Books"), (DASH, "VersusDash")):
            with self.subTest(project=url):
                self.assertIn(url, home["links"])
                project = browser_page(url)
                self.assertEqual(project["heading"], heading)
                self.assertIn(STUDIO, project["links"])

    def test_books_story_choices_and_manifest(self):
        shelf = browser_page(BOOKS)
        story_url = urljoin(BOOKS, "operation-snot/")
        self.assertIn(story_url, shelf["links"])
        story = browser_page(story_url)
        self.assertTrue(story.get("manifest"), "Story has no web manifest link")
        manifest_url = urljoin(story["url"], story["manifest"])
        self.assertEqual(manifest_url, urljoin(BOOKS, "site.webmanifest"))
        nose_url = urljoin(story_url, "nose.html")
        self.assertIn(nose_url, story["choices"])
        nose = browser_page(nose_url)
        for route in ("scan.html", "defender.html", "anchor.html"):
            with self.subTest(choice=route):
                self.assertIn(urljoin(story_url, route), nose["choices"])
        scan = browser_page(urljoin(story_url, "scan.html"))
        self.assertIn(urljoin(story_url, "lookout.html"), scan["choices"])
        status, manifest = http_get(manifest_url)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(manifest)["start_url"], "/")

    def test_versusdash_legal_navigation(self):
        landing = browser_page(DASH)
        for route in ("privacy/", "terms/"):
            with self.subTest(legal_page=route):
                url = urljoin(DASH, route)
                self.assertIn(url, landing["links"])
                legal = browser_page(url)
                self.assertEqual(legal["url"], url)
                self.assertTrue(legal["heading"])

    def test_myth_redirect_and_legacy_download(self):
        self.assertEqual(browser_page(LEGACY_MYTH)["url"], MYTH)
        myth = browser_page(MYTH)
        downloads = [link for link in myth["links"] if link.startswith(MYTH + "downloads/")]
        archive = next((link for link in downloads if link.endswith(".zip")), None)
        self.assertIsNotNone(archive, "Myth has no ZIP download link")
        self.assertIn(archive + ".sha256", downloads)
        legacy_archive = urljoin(LEGACY_MYTH, archive.removeprefix(MYTH))
        for url in (archive, legacy_archive):
            with self.subTest(download=url):
                checksum_status, checksum = http_get(url + ".sha256")
                archive_status, content = http_get(url)
                self.assertEqual((checksum_status, archive_status), (200, 200))
                self.assertEqual(hashlib.sha256(content).hexdigest(), checksum.decode().split()[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
