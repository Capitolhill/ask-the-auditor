"""Find and download the VAGO performance audit reports this project answers questions about.

Why this works the way it does:
- VAGO's robots.txt disallows /search/, so we do NOT use the site's report search.
  Instead we read the public sitemap, which lists every /report/ page.
- Report pages carry no "type" or "sector" field, so we decide what is in scope
  from the tabled date, the title and the summary text (see TOPIC_WORDS, EXCLUDE_TITLE).
  The resulting list is written to data/reports.csv, checked by hand and committed.
- PDFs are downloaded to data/pdfs/ (git-ignored). VAGO's copyright terms allow
  fair dealing for research and review, not republishing, so we commit only URLs.

Run:  uv run python -m ask_the_auditor.corpus discover   # builds data/reports.csv
      uv run python -m ask_the_auditor.corpus download   # fetches PDFs listed there
"""

import csv
import html
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import unquote, urljoin

import httpx

SITE = "https://www.audit.vic.gov.au"
DATA = Path("data")
REPORTS_CSV = DATA / "reports.csv"
PDF_DIR = DATA / "pdfs"
CACHE_DIR = DATA / "cache" / "pages"  # raw report pages, so reruns don't hit VAGO again
USER_AGENT = "ask-the-auditor research script (personal, non-commercial)"
DELAY_SECONDS = 1.0  # be polite: one request a second

# Five years back from the project date (December 2026).
EARLIEST = date(2021, 12, 1)

# A report is in scope if its title or summary mentions one of these.
TOPIC_WORDS = [
    "health", "hospital", "ambulance", "mental", "aged care", "disability", "ndis",
    "child protection", "out-of-home care", "out of home care", "foster", "kinship",
    "family violence", "families", "human services", "homeless", "social housing",
    "public housing", "drug", "alcohol", "patient", "clinical", "medical", "maternal",
    "emergency department", "surgery", "suicide", "carer", "prison health", "guardianship",
]

# Reports the keyword rule lets in but a person reading them would not call
# health or human services. Decided by hand; the README summarises these reasons.
HAND_EXCLUDED = {
    "supporting-students-disability": "school education, outside the health and human services scope",
    "principal-health-and-wellbeing": "school education, outside the health and human services scope",
    "reducing-harm-caused-drugs-victorian-roads": "policing: roadside drug testing",
    "staff-wellbeing-fire-rescue-victoria": "fire service workforce, not a health service",
    "regulating-food-safety": "council regulation of food businesses",
    "investing-early-intervention-initiatives": "whole-of-government budget framework",
}

# Titles that are not performance audits (financial audit results, corporate documents).
EXCLUDE_TITLE = re.compile(
    r"annual (plan|report)|results of|financial report|auditor-general's report on|"
    r"quality management|budget estimates|acquittal|transmittal|our insights|"
    r"local government|technical and further education|water entities|universities",
    re.IGNORECASE,
)


def client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=60
    )


def report_urls_from_sitemap(http: httpx.Client) -> list[str]:
    """Every /report/ page URL listed in VAGO's sitemap (which is split into pages)."""
    index = http.get(f"{SITE}/sitemap.xml").text
    sitemap_pages = re.findall(r"<loc>([^<]+)</loc>", index)
    urls = []
    for page in sitemap_pages:
        time.sleep(DELAY_SECONDS)
        urls += re.findall(r"<loc>([^<]+/report/[^<]+)</loc>", http.get(page).text)
    # The sitemap writes a double slash ("//report/"); normalise it.
    return sorted({u.replace(".au//", ".au/") for u in urls})


def fetch_page(http: httpx.Client, url: str) -> str:
    """Report page HTML, from the local cache when we already have it."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = CACHE_DIR / (url.rstrip("/").rsplit("/", 1)[-1] + ".html")
    if cached.exists():
        return cached.read_text(errors="ignore")
    time.sleep(DELAY_SECONDS)
    page = http.get(url).text
    cached.write_text(page)
    return page


def parse_report_page(url: str, page: str) -> dict:
    """Pull title, tabled date, summary and main PDF link out of a report page."""
    title = re.search(r'<meta name="twitter:title" content="([^"]*)"', page)
    summary = re.search(r'<meta name="description" content="([^"]*)"', page)
    tabled = re.search(r"Tabled:\s*(?:<[^>]+>\s*)*(\d{1,2} \w+ \d{4})", page)
    pdfs = re.findall(r'href="([^"]+\.pdf)"', page)
    return {
        "url": url,
        "slug": url.rstrip("/").rsplit("/", 1)[-1],
        "title": html.unescape(title.group(1)) if title else "",
        "tabled": (
            datetime.strptime(tabled.group(1), "%d %B %Y").date().isoformat()
            if tabled else ""
        ),
        "summary": html.unescape(summary.group(1)) if summary else "",
        "examined": what_we_examined(page),
        "pdf_url": main_pdf(pdfs),
    }


def what_we_examined(page: str) -> str:
    """The 'What we examined' paragraph of the audit snapshot: it names the agencies audited."""
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))
    found = re.search(r"What we examined (.+?) (?:Why this is important|What we concluded)", text)
    return found.group(1).strip()[:600] if found else ""


def main_pdf(pdf_links: list[str]) -> str:
    """The full report PDF: not an appendix, transcript, letter or summary sheet."""
    skip = re.compile(r"appendix|transcript|transmittal|letter|snapshot|summary|easy.?english|"
                      r"fact.?sheet|infographic|accessible", re.IGNORECASE)
    candidates = [urljoin(SITE, p) for p in pdf_links if not skip.search(unquote(p))]
    # Pages link the same file twice (relative and absolute); keep order, drop repeats.
    candidates = list(dict.fromkeys(candidates))
    return candidates[0] if candidates else ""


def in_scope(report: dict) -> bool:
    if not report["tabled"] or date.fromisoformat(report["tabled"]) < EARLIEST:
        return False
    if EXCLUDE_TITLE.search(report["title"]) or report["slug"] in HAND_EXCLUDED:
        return False
    text = f'{report["title"]} {report["summary"]}'.lower()
    return any(word in text for word in TOPIC_WORDS)


def discover() -> None:
    with client() as http:
        urls = report_urls_from_sitemap(http)
        print(f"{len(urls)} report pages in sitemap")
        reports = []
        for i, url in enumerate(urls, 1):
            report = parse_report_page(url, fetch_page(http, url))
            if in_scope(report):
                reports.append(report)
            if i % 50 == 0:
                print(f"  checked {i}/{len(urls)}, {len(reports)} in scope")
    reports.sort(key=lambda r: r["tabled"])
    DATA.mkdir(exist_ok=True)
    with REPORTS_CSV.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(reports[0].keys()))
        writer.writeheader()
        writer.writerows(reports)
    print(f"wrote {len(reports)} reports to {REPORTS_CSV}")


def load_reports() -> list[dict]:
    with REPORTS_CSV.open() as f:
        return list(csv.DictReader(f))


def pdf_path(report: dict) -> Path:
    return PDF_DIR / f'{report["slug"]}.pdf'


def download() -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    with client() as http:
        for report in load_reports():
            target = pdf_path(report)
            if target.exists() or not report["pdf_url"]:
                continue
            time.sleep(DELAY_SECONDS)
            response = http.get(report["pdf_url"])
            response.raise_for_status()
            target.write_bytes(response.content)
            print(f'downloaded {report["slug"]} ({len(response.content) // 1024} KB)')


if __name__ == "__main__":
    {"discover": discover, "download": download}[sys.argv[1]]()
