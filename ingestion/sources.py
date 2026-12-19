"""Document sources: local files, public URLs and DOI identifiers.

Network safeguards: HTTPS only, public hosts only (loopback / private / link-local addresses are
refused), bounded size and time, TLS verification always on. Bot-challenge pages are reported, never
bypassed.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import time
import urllib.parse
from pathlib import Path

import requests

from .registry import NR

DEFAULT_MAX_MB = 150
# Honest, short identifier. A longer string containing a URL is refused by some publisher firewalls (HTTP 403).
USER_AGENT = "fchp-ingest/1.0 (research tool)"
CROSSREF = "https://api.crossref.org/works/"
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


class SourceError(Exception):
    """A source could not be read; the message is safe to show to the user."""


# ------------------------------------------------------------------ local

def iter_local_pdfs(source: str | Path):
    """Yield PDF paths under a file or folder (recursive, sorted for a deterministic order)."""
    p = Path(source).expanduser()
    if p.is_file():
        if p.suffix.lower() != ".pdf":
            raise SourceError(f"not a PDF file: {p.name}")
        yield p
    elif p.is_dir():
        yield from sorted(q for q in p.rglob("*") if q.is_file() and q.suffix.lower() == ".pdf")
    else:
        raise SourceError(f"source does not exist: {source}")


def read_local(path: Path, max_mb: int = DEFAULT_MAX_MB) -> bytes:
    if path.stat().st_size > max_mb * 1024 * 1024:
        raise SourceError(f"file larger than {max_mb} MB: {path.name}")
    return path.read_bytes()


# ------------------------------------------------------------------ URL

def normalise_doi(doi: str) -> str:
    d = doi.strip()
    d = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", d, flags=re.I)
    if not DOI_RE.match(d):
        raise SourceError(f"not a valid DOI: {doi!r}")
    return d.lower()


def _assert_public_https(url: str) -> None:
    u = urllib.parse.urlparse(url)
    if u.scheme != "https":
        raise SourceError(f"only https URLs are accepted: {url}")
    if not u.hostname:
        raise SourceError(f"URL has no host: {url}")
    if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"):
        return  # traffic goes through a proxy: the local resolution of the host says nothing about the target
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise SourceError(f"host cannot be resolved: {u.hostname} ({exc})") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise SourceError(f"refusing non-public address for {u.hostname}")


def download(url: str, max_mb: int = DEFAULT_MAX_MB, timeout: int = 60, retries: int = 2,
             session: requests.Session | None = None) -> tuple[bytes, dict]:
    """Download a URL into memory. Returns (bytes, info) with the final URL and content type."""
    s = session or requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*;q=0.5"})
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            _assert_public_https(url)
            with s.get(url, stream=True, timeout=timeout, allow_redirects=True) as r:
                for h in r.history + [r]:   # every hop must also be https
                    if not h.url.startswith("https://"):
                        raise SourceError(f"redirect to a non-https URL: {h.url}")
                if r.status_code in (403, 429, 503) and "text/html" in r.headers.get("content-type", ""):
                    raise SourceError(f"HTTP {r.status_code}: the server refuses automated download "
                                      f"(bot protection or rate limit); download manually from the official URL")
                if r.status_code >= 400:
                    if r.status_code in (500, 502, 504) and attempt < retries:
                        time.sleep(2 * (attempt + 1))
                        continue
                    raise SourceError(f"HTTP {r.status_code} for {url}")
                chunks, size, cap = [], 0, max_mb * 1024 * 1024
                for chunk in r.iter_content(65536):
                    size += len(chunk)
                    if size > cap:
                        raise SourceError(f"download exceeds {max_mb} MB")
                    chunks.append(chunk)
                return b"".join(chunks), {"final_url": r.url, "content_type": r.headers.get("content-type", "")}
        except requests.RequestException as exc:
            last = exc
            time.sleep(1 + attempt)
    raise SourceError(f"network error for {url}: {str(last)[:120]}")


# ------------------------------------------------------------------ DOI / Crossref

CC_RE = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z\-]+)/([\d.]+)(?:/([a-z]+))?", re.I)


def spdx_from_url(url: str) -> str:
    """Map a Creative Commons URL to an SPDX-style identifier; NR for anything else."""
    m = CC_RE.search(url or "")
    if not m:
        return NR
    kind, code, version, juris = m.groups()
    if kind.lower() == "publicdomain":
        return "CC0-1.0" if code.lower() == "zero" else NR
    ident = f"CC-{code.upper()}-{version}"
    return ident + (f"-{juris.upper()}" if juris else "")


def permission_from_spdx(spdx: str) -> tuple[str, str]:
    """(redistribution_permission, conditions) implied by a Creative Commons identifier.

    Only an explicit Creative Commons licence is interpreted. Everything else is 'unverified'.
    """
    if spdx == NR:
        return "unverified", "no open licence identified"
    if spdx == "CC0-1.0":
        return "yes", "none"
    m = re.match(r"CC-(BY(?:-NC)?(?:-SA)?(?:-ND)?)-", spdx)
    if not m:
        return "unverified", "licence not recognised"
    code = m.group(1)
    conds = ["attribution"]
    if "NC" in code:
        conds.append("non-commercial use only")
    if "SA" in code:
        conds.append("share-alike")
    if "ND" in code:
        conds.append("unmodified copies only (no derivatives)")
    return ("yes" if code == "BY" else "yes_with_conditions"), "; ".join(conds)


def crossref_lookup(doi: str, mailto: str | None = None, session: requests.Session | None = None, retries: int = 4) -> dict:
    """Metadata of a DOI from Crossref. Only fields present in the response are filled."""
    d = normalise_doi(doi)
    s = session or requests.Session()
    params = {"mailto": mailto} if mailto else {}
    s.headers.update({"User-Agent": USER_AGENT})
    r = None
    for attempt in range(retries + 1):
        try:
            r = s.get(CROSSREF + urllib.parse.quote(d), params=params, timeout=30)
        except requests.RequestException as exc:
            raise SourceError(f"Crossref unreachable: {str(exc)[:100]}") from exc
        if r.status_code != 429 or attempt == retries:
            break
        try:
            wait = min(float(r.headers.get("Retry-After", "")), 60.0)
        except ValueError:
            wait = 5.0 * (attempt + 1)
        time.sleep(wait)
    if r.status_code == 404:
        raise SourceError(f"DOI not found in Crossref: {d}")
    if r.status_code == 429:
        raise SourceError("Crossref rate limit reached; retry later or pass --mailto to use the polite pool")
    if r.status_code >= 400:
        raise SourceError(f"Crossref HTTP {r.status_code} for {d}")
    m = r.json()["message"]
    authors = "; ".join(
        (a.get("family", "") + (", " + a["given"] if a.get("given") else "")).strip(", ")
        for a in m.get("author", []) if a.get("family"))
    if not authors and m.get("author"):
        authors = "; ".join(a.get("name", "") for a in m["author"] if a.get("name"))
    year = (m.get("issued", {}).get("date-parts") or [[None]])[0][0]
    lic_urls = [l["URL"] for l in m.get("license", []) if l.get("content-version") in ("vor", "am", None)]
    lic_url = next((u for u in lic_urls if CC_RE.search(u)), NR)
    pdf = next((l["URL"] for l in m.get("link", []) if l.get("content-type") == "application/pdf"), NR)
    if pdf == NR:
        pdf = next((l["URL"] for l in m.get("link", []) if l["URL"].lower().rstrip("/").endswith("pdf")), NR)
    spdx = spdx_from_url(lic_url)
    perm, cond = permission_from_spdx(spdx)
    container = (m.get("container-title") or [m.get("publisher") or NR])[0]
    return {
        "doi": d, "title": re.sub(r"\s+", " ", (m.get("title") or [NR])[0]).strip(), "authors": authors or NR,
        "year": str(year) if year else NR, "official_url": m.get("URL", f"https://doi.org/{d}"), "pdf_url": pdf,
        "document_type": {"journal-article": "journal_article", "report": "technical_report",
                          "book-chapter": "book_chapter"}.get(m.get("type", ""), m.get("type") or NR),
        "source_org": container, "license": spdx, "license_url": lic_url,
        "license_evidence": f"Crossref metadata for DOI {d} (publisher-declared)" if lic_url != NR else NR,
        "redistribution_permission": perm, "redistribution_conditions": cond,
    }
