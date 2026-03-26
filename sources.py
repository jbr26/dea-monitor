"""
Sources — Polling logic for each data source.

Each poll_* function:
1. Fetches data from its source
2. Filters for relevant documents
3. Checks against SQLite for duplicates
4. Returns list of new matches (dicts with title, body, url, source)

Sources:
  1. Federal Register Public Inspection API (primary)
  2. Federal Register Published Documents API (fallback)
  3. Regulations.gov API (DEA-1362 docket)
  4. DEA.gov NPRM page scrape (diff-based)
  5. DEA.gov press releases page scrape
"""

import re
import hashlib
import logging
from datetime import datetime

import requests
from bs4 import BeautifulSoup

import config
import db

log = logging.getLogger("dea_monitor.sources")

# Shared session
_session = requests.Session()
_session.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
})


def _keyword_match(text: str) -> list:
    """Check text against keyword list. Returns matched keywords."""
    if not text:
        return []
    lower = text.lower()
    return [kw for kw in config.KEYWORDS if kw.lower() in lower]


def _is_new(source: str, identifier: str, title: str, url: str, raw: dict = None) -> bool:
    """Check if document is new, mark as seen if so."""
    h = db.doc_hash(source, identifier)
    if db.is_seen(h):
        return False
    db.mark_seen(h, source, title, url, raw)
    return True


# ─────────────────────────────────────────────────────────────────
# Source 1: Federal Register — Public Inspection Documents
# ─────────────────────────────────────────────────────────────────

def poll_federal_register_inspection() -> list:
    """
    Poll /api/v1/public-inspection-documents/current.json

    Filters:
    - agency = drug-enforcement-administration
    - type = Rule or Presidential Document
    - keyword match on title/abstract
    """
    source = "fed_register_inspection"
    url = "https://www.federalregister.gov/api/v1/public-inspection-documents/current.json"
    matches = []

    try:
        resp = _session.get(url, timeout=30, params={
            "conditions[agencies][]": "drug-enforcement-administration",
            "per_page": 100,
        })
        resp.raise_for_status()
        data = resp.json()

        results = data.get("results", [])
        log.info("[%s] Fetched %d documents", source, len(results))

        for doc in results:
            doc_type = doc.get("type", "")
            title = doc.get("title", "")
            abstract = doc.get("abstract", "") or ""
            doc_number = doc.get("document_number", "")
            agencies = [a.get("slug", "") for a in doc.get("agencies", [])]

            # Filter 1: agency must be DEA
            if "drug-enforcement-administration" not in agencies:
                continue

            # Filter 2: document type
            if doc_type not in config.FEDERAL_REGISTER_DOC_TYPES:
                continue

            # Filter 3: keyword match on title or abstract
            kw_hits = _keyword_match(f"{title} {abstract}")
            if not kw_hits:
                continue

            doc_url = doc.get("html_url", "") or doc.get("pdf_url", "")
            identifier = doc_number or title

            if _is_new(source, identifier, title, doc_url, doc):
                matches.append({
                    "title": title,
                    "body": (
                        f"Type: {doc_type}\n"
                        f"Document #: {doc_number}\n"
                        f"Keywords: {', '.join(kw_hits)}\n"
                        f"Abstract: {abstract[:300]}"
                    ),
                    "url": doc_url,
                    "source": source,
                })

        db.log_poll(source, "ok", len(matches))

    except Exception as e:
        log.error("[%s] Error: %s", source, e)
        db.log_poll(source, "error", details=str(e))

    return matches


# ─────────────────────────────────────────────────────────────────
# Source 2: Federal Register — Published Documents (fallback)
# ─────────────────────────────────────────────────────────────────

def poll_federal_register_published() -> list:
    """
    Fallback: poll /api/v1/documents.json for recently published DEA docs.
    Documents appear here after they leave public inspection.
    """
    source = "fed_register_published"
    url = "https://www.federalregister.gov/api/v1/documents.json"
    matches = []

    try:
        resp = _session.get(url, timeout=30, params={
            "conditions[agencies][]": "drug-enforcement-administration",
            "conditions[type][]": ["RULE", "PRES_DOC"],
            "order": "newest",
            "per_page": 20,
        })
        resp.raise_for_status()
        data = resp.json()

        results = data.get("results", [])
        log.info("[%s] Fetched %d documents", source, len(results))

        for doc in results:
            title = doc.get("title", "")
            abstract = doc.get("abstract", "") or ""
            doc_number = doc.get("document_number", "")
            doc_type = doc.get("type", "")

            kw_hits = _keyword_match(f"{title} {abstract}")
            if not kw_hits:
                continue

            doc_url = doc.get("html_url", "")
            identifier = doc_number or title

            if _is_new(source, identifier, title, doc_url, doc):
                pub_date = doc.get("publication_date", "")
                matches.append({
                    "title": title,
                    "body": (
                        f"Type: {doc_type}\n"
                        f"Published: {pub_date}\n"
                        f"Document #: {doc_number}\n"
                        f"Keywords: {', '.join(kw_hits)}\n"
                        f"Abstract: {abstract[:300]}"
                    ),
                    "url": doc_url,
                    "source": source,
                })

        db.log_poll(source, "ok", len(matches))

    except Exception as e:
        log.error("[%s] Error: %s", source, e)
        db.log_poll(source, "error", details=str(e))

    return matches


# ─────────────────────────────────────────────────────────────────
# Source 3: Regulations.gov — DEA-1362 Docket
# ─────────────────────────────────────────────────────────────────

def poll_regulations_gov() -> list:
    """
    Poll Regulations.gov API for new documents in docket DEA-1362.
    Requires a free API key from https://api.data.gov/signup/
    """
    source = "regulations_gov"

    if not config.REGULATIONS_GOV_API_KEY:
        log.debug("[%s] No API key configured, skipping", source)
        db.log_poll(source, "skipped", details="No API key")
        return []

    url = "https://api.regulations.gov/v4/documents"
    matches = []

    try:
        resp = _session.get(url, timeout=30, params={
            "filter[docketId]": config.REGULATIONS_GOV_DOCKET,
            "sort": "-postedDate",
            "page[size]": 25,
            "api_key": config.REGULATIONS_GOV_API_KEY,
        })
        resp.raise_for_status()
        data = resp.json()

        results = data.get("data", [])
        log.info("[%s] Fetched %d documents from docket %s",
                 source, len(results), config.REGULATIONS_GOV_DOCKET)

        for item in results:
            attrs = item.get("attributes", {})
            doc_id = item.get("id", "")
            title = attrs.get("title", "")
            doc_type = attrs.get("documentType", "")
            posted = attrs.get("postedDate", "")
            obj_id = attrs.get("objectId", doc_id)

            # All documents in DEA-1362 are relevant, but prioritize keyword hits
            kw_hits = _keyword_match(title)
            relevance = "keyword match" if kw_hits else "docket match"

            doc_url = f"https://www.regulations.gov/document/{doc_id}"

            if _is_new(source, doc_id, title, doc_url, attrs):
                matches.append({
                    "title": f"[Regulations.gov] {title}",
                    "body": (
                        f"Docket: {config.REGULATIONS_GOV_DOCKET}\n"
                        f"Type: {doc_type}\n"
                        f"Posted: {posted}\n"
                        f"Match: {relevance}\n"
                        f"{'Keywords: ' + ', '.join(kw_hits) if kw_hits else ''}"
                    ),
                    "url": doc_url,
                    "source": source,
                })

        db.log_poll(source, "ok", len(matches))

    except Exception as e:
        log.error("[%s] Error: %s", source, e)
        db.log_poll(source, "error", details=str(e))

    return matches


# ─────────────────────────────────────────────────────────────────
# Source 4: DEA.gov NPRM Page — via Wayback Machine diff detection
# ─────────────────────────────────────────────────────────────────

def _fetch_wayback_snapshot(url: str) -> tuple:
    """
    Fetch the latest Wayback Machine snapshot of a URL.
    Returns (snapshot_html, snapshot_timestamp) or (None, None).
    """
    # Get latest available snapshot
    resp = _session.get(
        "https://archive.org/wayback/available",
        params={"url": url, "timestamp": datetime.utcnow().strftime("%Y%m%d")},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()

    snapshot = data.get("archived_snapshots", {}).get("closest", {})
    if not snapshot or not snapshot.get("available"):
        return None, None

    snap_url = snapshot["url"]
    snap_ts = snapshot.get("timestamp", "")

    # Fetch the actual snapshot content
    content_resp = _session.get(snap_url, timeout=30)
    content_resp.raise_for_status()

    return content_resp.text, snap_ts


def poll_dea_nprm_page() -> list:
    """
    Monitor DEA NPRM page for changes via Wayback Machine snapshots.
    Compares latest snapshot against our cached version.
    Alert on any new links containing 'final', 'order', etc.
    """
    source = "dea_nprm_scrape"
    url = config.DEA_NPRM_URL
    matches = []

    try:
        html, snap_ts = _fetch_wayback_snapshot(url)
        if not html:
            log.debug("[%s] No Wayback snapshot available", source)
            db.log_poll(source, "ok", 0, "no snapshot")
            return []

        current_hash = hashlib.sha256(html.encode()).hexdigest()[:32]
        _, prev_hash = db.get_cached_page(url)

        if prev_hash == current_hash:
            log.debug("[%s] No changes since last check (snapshot %s)", source, snap_ts)
            db.log_poll(source, "ok", 0, f"no change (snap {snap_ts})")
            return []

        # Parse page for links
        soup = BeautifulSoup(html, "html.parser")
        links = soup.find_all("a", href=True)

        kw_pattern = re.compile(
            "|".join(config.DEA_SCRAPE_LINK_KEYWORDS), re.IGNORECASE
        )

        for link in links:
            href = link.get("href", "")
            text = link.get_text(strip=True)
            combined = f"{text} {href}"

            if not kw_pattern.search(combined):
                continue

            cannabis_hits = _keyword_match(combined)

            # Resolve URLs — strip Wayback prefix if present
            clean_href = href
            if "/web/" in href and "dea.gov" in href:
                # Extract original URL from Wayback rewritten link
                idx = href.find("dea.gov")
                clean_href = "https://www." + href[idx:]
            elif href.startswith("/"):
                clean_href = f"https://www.dea.gov{href}"
            elif not href.startswith("http"):
                clean_href = f"https://www.dea.gov/{href}"

            identifier = f"{text}::{clean_href}"

            if _is_new(source, identifier, text, clean_href):
                matches.append({
                    "title": f"[DEA NPRM Page] New link: {text[:100]}",
                    "body": (
                        f"Link text: {text}\n"
                        f"URL: {clean_href}\n"
                        f"Wayback snapshot: {snap_ts}\n"
                        f"Page changed from previous cached version\n"
                        f"{'Cannabis keywords: ' + ', '.join(cannabis_hits) if cannabis_hits else ''}"
                    ),
                    "url": clean_href,
                    "source": source,
                })

        if not matches and prev_hash is not None:
            log.info("[%s] Page changed but no new keyword links (snap %s)", source, snap_ts)
            db.log_poll(source, "ok", 0, f"page changed, no keyword links (snap {snap_ts})")
        else:
            db.log_poll(source, "ok", len(matches), f"snap {snap_ts}")

        db.set_cached_page(url, html, current_hash)

    except Exception as e:
        log.error("[%s] Error: %s", source, e)
        db.log_poll(source, "error", details=str(e))

    return matches


# ─────────────────────────────────────────────────────────────────
# Source 5: DEA Press Releases & Cannabis News — via Google News RSS
# ─────────────────────────────────────────────────────────────────

def poll_dea_press_releases() -> list:
    """
    Monitor DEA cannabis/rescheduling news via Google News RSS.
    DEA.gov blocks direct scraping (Akamai WAF), so we use Google News
    RSS filtered to dea.gov and cannabis-related terms as a reliable proxy.
    """
    source = "dea_press_releases"
    matches = []

    queries = [
        "DEA cannabis rescheduling site:dea.gov",
        "DEA marijuana schedule site:dea.gov",
        "DEA cannabis final rule",
        "DEA marijuana rescheduling order",
    ]

    try:
        for query in queries:
            resp = _session.get(
                "https://news.google.com/rss/search",
                params={
                    "q": query,
                    "hl": "en-US",
                    "gl": "US",
                    "ceid": "US:en",
                },
                timeout=20,
            )
            resp.raise_for_status()

            soup = BeautifulSoup(resp.text, "xml")
            items = soup.find_all("item")

            for item in items:
                title = item.find("title")
                link = item.find("link")
                pub_date = item.find("pubDate")

                if not title or not link:
                    continue

                title_text = title.get_text(strip=True)
                link_url = link.get_text(strip=True)
                pub_str = pub_date.get_text(strip=True) if pub_date else ""

                kw_hits = _keyword_match(title_text)
                if not kw_hits:
                    continue

                identifier = f"{title_text}::{link_url}"

                if _is_new(source, identifier, title_text, link_url):
                    matches.append({
                        "title": f"[DEA/Cannabis News] {title_text[:100]}",
                        "body": (
                            f"Headline: {title_text}\n"
                            f"Published: {pub_str}\n"
                            f"Keywords: {', '.join(kw_hits)}\n"
                            f"Query: {query}"
                        ),
                        "url": link_url,
                        "source": source,
                    })

        db.log_poll(source, "ok", len(matches))

    except Exception as e:
        log.error("[%s] Error: %s", source, e)
        db.log_poll(source, "error", details=str(e))

    return matches
