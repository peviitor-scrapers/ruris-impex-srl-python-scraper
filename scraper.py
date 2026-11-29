#!/usr/bin/env python3
"""Scraper pentru RURIS IMPEX SRL (CIF 5045437) - peviitor.ro.

Sursa: pagina publică de cariere a firmei, https://www.ruris.ro/cariere/ .
Pagina e statică, fără linkuri separate și fără ``datePosted``; conține 4
posturi (Sudor MIG/MAG, Vopsitor, Consilier Vânzări Magazin, Agent Vânzări),
cu una sau mai multe localități. Folosim ancore stabile (#slug-titlu) ca URL.

Prospețime: Common Crawl 08.09.2026 (CC-MAIN-2026-39) arată încă mesajul
„În acest moment, refacem secțiunea de Cariere”, iar la 29.11.2026 anunțurile
sunt prezente -> au apărut după 08.09.2026. Încărcarea e permisă cel mult
180 de zile de la 09.09.2026 (`FRESH_FROM`).

Verificări înainte de scraper (29.11.2026):
  - /v1/scraper/jobs/?cif=5045437 -> 404 (0 joburi);
  - /v1/search/?company=RURIS -> 404 (0 joburi);
  - ANOFM după CIF -> 0; căutare code în orgurile peviitor-ro /
    peviitor-scrapers -> 0 (niciun scraper existent pentru ruris.ro).

Reguli respectate:
  - numai GET public către sursă, cu retry pentru erori temporare;
  - GDPR: nu citim și nu trimitem e-mailul, telefoanele sau numele persoanelor
    din paragraful de aplicare (tăiem pagina înainte de „Dacă vrei...”);
  - anti-dublare: înainte de upload verificăm URL-urile deja prezente pe CIF;
  - dry-run implicit, `--upload` explicit.

Rulare:
    python scraper.py            # dry run, nimic nu se trimite
    python scraper.py --upload   # trimite joburile către peviitor
"""

import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timezone

CIF = "5045437"
COMPANY = "RURIS IMPEX SRL"
SOURCE_URL = "https://www.ruris.ro/cariere/"
PEVIITOR_SEARCH_URL = f"https://api.peviitor.ro/v1/scraper/jobs/?cif={CIF}"
UPLOAD_URL = "https://api.peviitor.ro/v1/scraper/jobs/upload/"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 "
              "(compatible; peviitor-ruris-scraper)")
FRESH_FROM = date(2026, 9, 9)  # ziua următoare capturii CC fără anunțuri
FRESH_DAYS = 180
RETRYABLE = (403, 408, 425, 429, 500, 502, 503, 504)

KNOWN_LOCALITIES = {
    "craiova": "Craiova",
    "sibiu": "Sibiu",
    "oradea": "Oradea",
    "constanta": "Constanța",
    "buzau": "Buzău",
    "bacau": "Bacău",
    "timisoara": "Timișoara",
}
INTRO_TITLES = {"cariere la ruris", "cariere"}
TAG_RE = re.compile(r"<[^>]+>")
DESC_RE = re.compile(r'<div class="col-md-12 desc">(.*?)</div>', re.S | re.I)
PARAGRAPH_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S | re.I)
BOLD_RE = re.compile(r"<b[^>]*>(.*?)</b>", re.S | re.I)
LOCALE_RE = re.compile(
    r"Loca[țt]i(?:e|i):\s*(.*?)(?:\s*\|\s*Posturi|\s+Responsabilit[ăa][țt]i|$)",
    re.I | re.S,
)


def fetch_text(url, attempts=5):
    """Download a public page/API response; retry transient HTTP/network errors."""
    last = None
    for attempt in range(1, attempts + 1):
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        })
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code not in RETRYABLE or attempt == attempts:
                raise
        except Exception as exc:
            last = exc
            if attempt == attempts:
                raise
        delay = (15 * attempt
                 if isinstance(last, urllib.error.HTTPError) and last.code == 403
                 else 2 ** attempt)
        print(f"Încercarea {attempt}/{attempts} eșuată pentru {url}: {last}; "
              f"reîncerc în {delay}s...", file=sys.stderr)
        time.sleep(delay)
    raise last


def clean_text(fragment):
    """Strip HTML tags, decode entities and collapse whitespace."""
    if not isinstance(fragment, str):
        return ""
    return " ".join(html.unescape(TAG_RE.sub(" ", fragment)).split())


def strip_accents(text):
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(text).lower()).strip("-")


def normalize_locality(raw):
    """Keep the official Romanian spelling for the known cities."""
    value = clean_text(raw).strip()
    return KNOWN_LOCALITIES.get(strip_accents(value).lower(), value)


def parse_localities(raw):
    """Split „Sibiu (1 post), Oradea (2 posturi)” into official city names."""
    localities = []
    for part in raw.split(","):
        city = clean_text(re.sub(r"\([^)]*\)", "", part)).strip(" |.-")
        if not city:
            continue
        city = normalize_locality(city)
        if city not in localities:
            localities.append(city)
    return localities


def parse_jobs(page):
    """Extract the 4 static postings from the careers page (never the CV footer)."""
    block = DESC_RE.search(page)
    if not block:
        return []
    # GDPR: tot ce urmează după instrucțiunile de aplicare e exclus.
    content = re.split(r"Dacă vrei să faci parte", block.group(1), maxsplit=1,
                       flags=re.I)[0]
    paragraphs = [(m, clean_text(m.group(1))) for m in PARAGRAPH_RE.finditer(content)]
    jobs = []
    for index, (match, plain) in enumerate(paragraphs):
        if "Departament:" not in plain or not LOCALE_RE.search(plain):
            continue
        title = ""
        for bold in BOLD_RE.finditer(match.group(1)):
            candidate = clean_text(bold.group(1))
            if candidate:
                title = candidate
                break
        if not title or title.lower() in INTRO_TITLES:
            continue
        locale = LOCALE_RE.search(plain).group(1)
        localities = parse_localities(locale)
        if not localities:
            continue
        end = (paragraphs[index + 1][0].start()
               if index + 1 < len(paragraphs) else len(content))
        description = clean_text(content[match.end():end])
        jobs.append({
            "title": title,
            "url": f"{SOURCE_URL}#{slugify(title)}",
            "location": localities,
            "description": description,
        })
    return jobs


def existing_urls():
    """Job URLs already present in peviitor for this CIF (anti-duplication)."""
    try:
        raw = fetch_text(PEVIITOR_SEARCH_URL)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return set()
        raise RuntimeError(f"Nu pot verifica anti-dublare în peviitor: HTTP {exc.code}") from exc
    start = min([i for i in (raw.find("["), raw.find("{")) if i >= 0], default=-1)
    docs = []
    if start >= 0:
        try:
            parsed = json.loads(raw[start:])
            if isinstance(parsed, list):
                docs = parsed
            elif isinstance(parsed, dict):
                docs = (parsed.get("response") or {}).get("docs") or parsed.get("data") or []
        except ValueError:
            docs = []
    return {clean_text(doc.get("url")) for doc in docs
            if isinstance(doc, dict) and clean_text(doc.get("url"))}


def is_fresh(today=None):
    """The ads appeared after 08.09.2026; stop uploading after 180 days."""
    today = today or date.today()
    return 0 <= (today - FRESH_FROM).days <= FRESH_DAYS


def validate(job):
    errors = []
    title = job.get("title") or ""
    if len(title) < 3:
        errors.append("titlu lipsă")
    if len(title) > 200:
        errors.append("titlu > 200 caractere")
    url = job.get("url") or ""
    if not url.startswith("https://www.ruris.ro/cariere/#"):
        errors.append("URL-ul nu e o ancoră pe pagina de cariere RURIS")
    if "&" in url:
        errors.append("URL conține '&'")
    if not job.get("location"):
        errors.append("localitate lipsă")
    description = job.get("description", "")
    digits = re.sub(r"\D", "", description)
    if "@" in description or re.search(r"07\d{8}", digits):
        errors.append("date de contact în descriere")
    return errors


def build_job(job, scraped_at=None):
    """Convert one posted role into the peviitor JSON format (no personal data)."""
    scraped_at = scraped_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "url": job["url"],
        "title": job["title"],
        "company": COMPANY,
        "cif": CIF,
        "workmode": "on-site",
        "location": job["location"],
        "date": scraped_at,
        "status": "scraped",
    }


def upload(jobs):
    body = json.dumps(jobs, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        UPLOAD_URL,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def main():
    jobs = parse_jobs(fetch_text(SOURCE_URL))
    valid, rejected = [], []
    for job in jobs:
        (valid if not validate(job) else rejected).append(job)

    today = date.today()
    fresh = is_fresh(today)
    existing = existing_urls() if "--upload" in sys.argv else set()
    to_send = [build_job(job) for job in valid
               if job["url"] not in existing]

    print(f"Sursa: {SOURCE_URL}")
    print(f"Joburi găsite: {len(jobs)} | valide: {len(valid)} | respinse: {len(rejected)}")
    for job in valid:
        print(f"  ✓ {job['title']} | {', '.join(job['location'])} | {job['url']}")
    for job in rejected:
        print(f"  ✗ {job['title']} -> {'; '.join(validate(job))}")
    print(f"Proaspete (apărute după {FRESH_FROM.isoformat()}, <= {FRESH_DAYS} zile): {fresh}")
    if "--upload" in sys.argv:
        print(f"Deja în peviitor (nu se reîncarcă): {len(valid) - len(to_send)}")

    if not fresh:
        print("Pagina e prea veche pentru a încărca joburi fără dată de publicare.")
        to_send = []

    print("\nJSON pentru peviitor:")
    print(json.dumps(to_send, indent=2, ensure_ascii=False))

    if "--upload" in sys.argv:
        if to_send:
            print("Uploading...")
            print(upload(to_send))
        else:
            print("No valid jobs - nothing to upload.")
    else:
        print("DRY RUN - nothing was sent. Run with --upload to send the jobs.")


if __name__ == "__main__":
    main()
