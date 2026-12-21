#!/usr/bin/env python3
"""Print the /resume/ page to static/resume/Ben-Paternostro-Resume.pdf.

Builds the site, serves it on localhost and prints the page with headless
Chrome, so the PDF always matches the page's print styles. Standard library
only. Run it after changing the résumé's words or its design, then commit the PDF
and the stamp file beside the data.

    python3 scripts/build_resume_pdf.py            # uses google-chrome
    python3 scripts/build_resume_pdf.py --docker   # uses the Playwright image
    python3 scripts/build_resume_pdf.py --check    # is the PDF up to date?
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
STAMP = ROOT / "data" / "resume-pdf.sha256"
OUT = ROOT / "static" / "resume" / "Ben-Paternostro-Resume.pdf"
PAGES = 2

# Everything the PDF is made from
SOURCES = [
    "data/resume.toml",
    "templates/base.html",
    "templates/resume.html",
    "static/styles.css",
    "static/fonts/literata-var.woff2",
]

DOCKER_IMAGE = "mcr.microsoft.com/playwright:v1.61.1-noble"
DOCKER_CHROME = "/ms-playwright/chromium-1228/chrome-linux64/chrome"
CHROME_FLAGS = [
    "--headless=new",
    "--no-sandbox",
    "--disable-gpu",
    "--font-render-hinting=none",
    "--no-pdf-header-footer",
    "--virtual-time-budget=5000",
]


def stamp() -> str:
    """One hash for the PDF and everything it is made from."""
    digest = hashlib.sha256()
    for path in [*(ROOT / name for name in SOURCES), OUT]:
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def is_current() -> bool:
    return OUT.is_file() and STAMP.is_file() and STAMP.read_text().strip() == stamp()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def chrome_command(args: argparse.Namespace, folder: str) -> list[str]:
    if not args.docker:
        return [args.chrome]
    return [
        "docker", "run", "--rm", "--ipc=host", "--network", "host",
        "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
        "-v", f"{folder}:{folder}", DOCKER_IMAGE, DOCKER_CHROME,
    ]


def build(args: argparse.Namespace) -> None:
    with tempfile.TemporaryDirectory(prefix="resume-pdf-") as folder:
        site = pathlib.Path(folder) / "site"
        printed = pathlib.Path(folder) / "resume.pdf"
        handler = functools.partial(QuietHandler, directory=str(site))
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            url = f"http://127.0.0.1:{server.server_port}"
            subprocess.run(
                [args.zola, "build", "--base-url", url, "--output-dir", str(site), "--force"],
                cwd=ROOT, check=True, stdout=subprocess.DEVNULL,
            )
            threading.Thread(target=server.serve_forever, daemon=True).start()
            subprocess.run(
                [*chrome_command(args, folder), *CHROME_FLAGS, f"--print-to-pdf={printed}", f"{url}/resume/"],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
            )
            server.shutdown()
        data = printed.read_bytes()
    counts = [int(n) for n in re.findall(rb"/Count (\d+)", data)]
    if not data.startswith(b"%PDF") or max(counts, default=0) != PAGES:
        raise SystemExit(f"Expected a {PAGES}-page PDF, got page counts {counts}")
    # Links back to the site must not keep the temporary localhost address
    if url.encode() in data:
        raise SystemExit("The PDF still links to localhost")
    OUT.write_bytes(data)
    STAMP.write_text(stamp() + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(data):,} bytes, {PAGES} pages)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--zola", default="zola")
    parser.add_argument("--chrome", default="google-chrome")
    parser.add_argument("--docker", action="store_true", help="print with the Playwright image")
    parser.add_argument("--check", action="store_true", help="exit 1 if the PDF is out of date")
    args = parser.parse_args()
    if args.check:
        if not is_current():
            sys.exit("The résumé PDF is out of date. Run scripts/build_resume_pdf.py and commit it.")
        return
    build(args)


if __name__ == "__main__":
    main()
