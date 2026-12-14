#!/usr/bin/env python3
"""Lawful multi-source research discovery and full-text retrieval."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


USER_AGENT = "ResearchFulltextBroker/0.1 (+https://openai.com/codex)"
MAX_BYTES = 300 * 1024 * 1024
CSV_FIELDS = [
    "record_id",
    "document_type",
    "title",
    "authors_or_inventors",
    "assignee",
    "year",
    "publication_date",
    "venue",
    "doi",
    "patent_number",
    "report_number",
    "source_database",
    "source_url",
    "oa_status",
    "license",
    "fulltext_status",
    "fulltext_url",
    "local_path",
    "sha256",
    "failure_reason",
    "retrieved_at",
]


@dataclass
class Record:
    document_type: str
    title: str
    source_database: str
    source_url: str = ""
    authors_or_inventors: list[str] = field(default_factory=list)
    assignee: list[str] = field(default_factory=list)
    year: str = ""
    publication_date: str = ""
    venue: str = ""
    doi: str = ""
    patent_number: str = ""
    report_number: str = ""
    abstract: str = ""
    oa_status: str = "unknown"
    license: str = ""
    fulltext_candidates: list[str] = field(default_factory=list)
    fulltext_status: str = "not_attempted"
    fulltext_url: str = ""
    local_path: str = ""
    sha256: str = ""
    failure_reason: str = ""
    record_id: str = ""
    retrieved_at: str = ""

    def finalize_id(self) -> None:
        key = (
            self.doi.lower()
            or self.patent_number.lower()
            or self.report_number.lower()
            or normalize_title(self.title)
        )
        self.record_id = hashlib.sha256(
            (self.document_type + "\0" + key).encode("utf-8")
        ).hexdigest()[:20]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_title(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(value or "").lower()).strip()


def clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(str(value or "")))
    return re.sub(r"\s+", " ", text).strip()


def safe_filename(value: str, fallback: str = "document") -> str:
    text = clean_text(value)
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return (text[:140] or fallback).strip()


def http_get(
    url: str,
    *,
    accept: str = "*/*",
    timeout: int = 20,
    retries: int = 1,
) -> tuple[bytes, str, str]:
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise RuntimeError("response exceeded size limit")
                return (
                    data,
                    response.headers.get_content_type().lower(),
                    response.geturl(),
                )
        except Exception as exc:  # network errors are recorded by callers
            last_error = exc
            if attempt < retries:
                time.sleep(1 + attempt)
    raise RuntimeError(str(last_error))


def get_json(url: str, timeout: int = 40) -> Any:
    data, _, final_url = http_get(
        url, accept="application/json,text/plain,*/*", timeout=timeout
    )
    try:
        return json.loads(data.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise RuntimeError(f"invalid JSON from {final_url}: {exc}") from exc


def openalex_search(query: str, limit: int, year_from: str, year_to: str) -> list[Record]:
    params = {
        "search": query,
        "per_page": str(min(max(limit, 1), 100)),
        "sort": "cited_by_count:desc",
        "select": (
            "id,doi,title,publication_year,publication_date,type,authorships,"
            "primary_location,open_access,best_oa_location,cited_by_count"
        ),
    }
    filters = []
    if year_from:
        filters.append(f"from_publication_date:{year_from}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{year_to}-12-31")
    if filters:
        params["filter"] = ",".join(filters)
    mailto = os.getenv("OPENALEX_MAILTO") or os.getenv("UNPAYWALL_EMAIL")
    if mailto:
        params["mailto"] = mailto
    payload = get_json(
        "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    )
    records: list[Record] = []
    for item in payload.get("results", []):
        source = (item.get("primary_location") or {}).get("source") or {}
        best = item.get("best_oa_location") or {}
        oa = item.get("open_access") or {}
        record = Record(
            document_type="paper",
            title=clean_text(item.get("title")),
            source_database="OpenAlex",
            source_url=item.get("id", ""),
            authors_or_inventors=[
                clean_text((a.get("author") or {}).get("display_name"))
                for a in item.get("authorships", [])
                if (a.get("author") or {}).get("display_name")
            ],
            year=str(item.get("publication_year") or ""),
            publication_date=item.get("publication_date") or "",
            venue=clean_text(source.get("display_name")),
            doi=(item.get("doi") or "").replace("https://doi.org/", ""),
            oa_status=oa.get("oa_status") or ("open" if oa.get("is_oa") else "closed"),
            license=best.get("license") or "",
        )
        for candidate in (best.get("pdf_url"), oa.get("oa_url")):
            if candidate and candidate not in record.fulltext_candidates:
                record.fulltext_candidates.append(candidate)
        if record.title:
            records.append(record)
    return records


def crossref_search(query: str, limit: int, year_from: str, year_to: str) -> list[Record]:
    params = {
        "query.bibliographic": query,
        "rows": str(min(max(limit, 1), 100)),
        "select": "DOI,title,author,published,container-title,type,URL,link,license",
    }
    filters = []
    if year_from:
        filters.append(f"from-pub-date:{year_from}-01-01")
    if year_to:
        filters.append(f"until-pub-date:{year_to}-12-31")
    if filters:
        params["filter"] = ",".join(filters)
    mailto = os.getenv("OPENALEX_MAILTO") or os.getenv("UNPAYWALL_EMAIL")
    if mailto:
        params["mailto"] = mailto
    payload = get_json(
        "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    )
    records: list[Record] = []
    for item in (payload.get("message") or {}).get("items", []):
        published = (item.get("published") or {}).get("date-parts") or [[]]
        date_parts = published[0] if published else []
        record = Record(
            document_type="paper",
            title=clean_text((item.get("title") or [""])[0]),
            source_database="Crossref",
            source_url=item.get("URL") or "",
            authors_or_inventors=[
                " ".join(
                    part
                    for part in (a.get("given"), a.get("family"))
                    if part
                )
                for a in item.get("author", [])
            ],
            year=str(date_parts[0]) if date_parts else "",
            publication_date="-".join(str(x) for x in date_parts),
            venue=clean_text((item.get("container-title") or [""])[0]),
            doi=(item.get("DOI") or "").lower(),
            license=",".join(
                sorted(
                    {
                        lic.get("URL", "")
                        for lic in item.get("license", [])
                        if lic.get("URL")
                    }
                )
            ),
        )
        for link in item.get("link", []):
            if link.get("URL") and link.get("content-type") in {
                "application/pdf",
                "unspecified",
            }:
                record.fulltext_candidates.append(link["URL"])
        if record.title:
            records.append(record)
    return records


def europepmc_search(query: str, limit: int, year_from: str, year_to: str) -> list[Record]:
    date_clause = ""
    if year_from or year_to:
        start = f"{year_from}-01-01" if year_from else "1900-01-01"
        end = f"{year_to}-12-31" if year_to else "2100-12-31"
        date_clause = f' AND FIRST_PDATE:[{start} TO {end}]'
    params = {
        "query": query + date_clause,
        "format": "json",
        "pageSize": str(min(max(limit, 1), 100)),
        "resultType": "core",
    }
    payload = get_json(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
        + urllib.parse.urlencode(params)
    )
    records: list[Record] = []
    for item in (payload.get("resultList") or {}).get("result", []):
        doi = (item.get("doi") or "").lower()
        pmcid = item.get("pmcid") or ""
        record = Record(
            document_type="paper",
            title=clean_text(item.get("title")),
            source_database="Europe PMC",
            source_url=(
                f"https://europepmc.org/article/{item.get('source', 'MED')}/{item.get('id')}"
                if item.get("id")
                else ""
            ),
            authors_or_inventors=[
                name.strip()
                for name in (item.get("authorString") or "").rstrip(".").split(",")
                if name.strip()
            ],
            year=str(item.get("pubYear") or ""),
            publication_date=item.get("firstPublicationDate") or "",
            venue=clean_text(item.get("journalTitle")),
            doi=doi,
            oa_status="open" if item.get("isOpenAccess") == "Y" else "closed",
            license=item.get("license") or "",
            abstract=clean_text(item.get("abstractText")),
        )
        if pmcid:
            record.fulltext_candidates.append(f"pmc:{pmcid}")
        if doi:
            record.fulltext_candidates.append(f"https://doi.org/{doi}")
        if record.title:
            records.append(record)
    return records


def arxiv_search(query: str, limit: int) -> list[Record]:
    params = {
        "search_query": f'all:"{query}"',
        "start": "0",
        "max_results": str(min(max(limit, 1), 100)),
    }
    data, _, _ = http_get(
        "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(params),
        accept="application/atom+xml,application/xml,text/xml,*/*",
    )
    root = ET.fromstring(data)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    records: list[Record] = []
    for entry in root.findall("a:entry", ns):
        title = clean_text(entry.findtext("a:title", default="", namespaces=ns))
        if title.lower() == "error":
            continue
        arxiv_id = clean_text(entry.findtext("a:id", default="", namespaces=ns))
        published = entry.findtext("a:published", default="", namespaces=ns)
        record = Record(
            document_type="paper",
            title=title,
            source_database="arXiv",
            source_url=arxiv_id,
            authors_or_inventors=[
                clean_text(author.findtext("a:name", default="", namespaces=ns))
                for author in entry.findall("a:author", ns)
            ],
            year=published[:4],
            publication_date=published[:10],
            venue="arXiv",
            oa_status="open",
            abstract=clean_text(
                entry.findtext("a:summary", default="", namespaces=ns)
            ),
        )
        pdf_url = ""
        for link in entry.findall("a:link", ns):
            if link.attrib.get("title") == "pdf":
                pdf_url = link.attrib.get("href", "")
        if pdf_url:
            record.fulltext_candidates.append(pdf_url)
        if record.title:
            records.append(record)
    return records


def osti_search(query: str, limit: int) -> list[Record]:
    params = {
        "q": query,
        "rows": str(min(max(limit, 1), 100)),
    }
    payload = get_json(
        "https://www.osti.gov/api/v1/records?" + urllib.parse.urlencode(params)
    )
    records: list[Record] = []
    for item in payload if isinstance(payload, list) else payload.get("records", []):
        osti_id = str(item.get("osti_id") or item.get("id") or "")
        record = Record(
            document_type="report",
            title=clean_text(item.get("title")),
            source_database="OSTI",
            source_url=f"https://www.osti.gov/biblio/{osti_id}" if osti_id else "",
            authors_or_inventors=item.get("author_names") or item.get("authors") or [],
            year=(item.get("publication_date") or "")[:4],
            publication_date=item.get("publication_date") or "",
            venue=item.get("research_orgs") or "OSTI",
            doi=(item.get("doi") or "").lower(),
            report_number=item.get("report_number") or "",
            abstract=clean_text(item.get("description")),
            oa_status="public" if item.get("distribution") == "PUBLIC" else "restricted",
        )
        for link in item.get("links", []) or []:
            href = link.get("href") if isinstance(link, dict) else None
            if href:
                record.fulltext_candidates.append(urllib.parse.urljoin("https://www.osti.gov/", href))
        if record.title:
            records.append(record)
    return records


def ntrs_search(query: str, limit: int) -> list[Record]:
    params = {"q": query, "page.size": str(min(max(limit, 1), 100))}
    payload = get_json(
        "https://ntrs.nasa.gov/api/citations/search?" + urllib.parse.urlencode(params)
    )
    records: list[Record] = []
    for item in payload.get("results", []):
        report_numbers = item.get("otherReportNumbers") or []
        downloads = item.get("downloads") or []
        pdf_links = [
            urllib.parse.urljoin("https://ntrs.nasa.gov/", down.get("links", {}).get("pdf"))
            for down in downloads
            if isinstance(down, dict) and down.get("links", {}).get("pdf")
        ]
        record = Record(
            document_type="report",
            title=clean_text(item.get("title")),
            source_database="NASA NTRS",
            source_url=f"https://ntrs.nasa.gov/citations/{item.get('id')}",
            authors_or_inventors=[
                clean_text((entry.get("meta") or {}).get("author", {}).get("name"))
                for entry in item.get("authorAffiliations", [])
                if (entry.get("meta") or {}).get("author")
            ],
            year=(item.get("distributionDate") or "")[:4],
            publication_date=(item.get("distributionDate") or "")[:10],
            venue="NASA Technical Reports Server",
            report_number=report_numbers[0] if report_numbers else "",
            abstract=clean_text(item.get("abstract")),
            oa_status="public" if item.get("distribution") == "PUBLIC" else item.get("distribution", "").lower(),
            fulltext_candidates=pdf_links,
        )
        if record.title:
            records.append(record)
    return records


def worldbank_search(query: str, limit: int) -> list[Record]:
    params = {
        "format": "json",
        "qterm": query,
        "rows": str(min(max(limit, 1), 100)),
        "fl": "docna,display_title,docdt,url,pdfurl,txturl,count",
    }
    payload = get_json(
        "https://search.worldbank.org/api/v2/wds?" + urllib.parse.urlencode(params)
    )
    documents = payload.get("documents") or {}
    records: list[Record] = []
    for key, item in documents.items():
        if not isinstance(item, dict):
            continue
        doc_id = item.get("id") or key
        pdf_url = item.get("pdfurl") or ""
        title = clean_text(item.get("display_title") or item.get("docna"))
        record = Record(
            document_type="report",
            title=title,
            source_database="World Bank Documents",
            source_url=item.get("url")
            or (
                "https://documents.worldbank.org/en/publication/"
                f"documents-reports/documentdetail/{doc_id}"
            ),
            year=(item.get("docdt") or "")[:4],
            publication_date=(item.get("docdt") or "")[:10],
            venue="World Bank",
            report_number=str(doc_id),
            oa_status="public",
            fulltext_candidates=[pdf_url] if pdf_url else [],
        )
        if record.title:
            records.append(record)
    return records


def google_patents_search(query: str, limit: int) -> list[Record]:
    search_url = "https://patents.google.com/?"
    query_url = search_url + urllib.parse.urlencode({"q": query, "oq": query})
    data, _, final_url = http_get(query_url, accept="text/html,*/*")
    page = data.decode("utf-8", errors="replace")
    pattern = re.compile(
        r'<search-result-item[^>]*data-result=(["\'])(?P<json>.*?)\1',
        re.I | re.S,
    )
    records: list[Record] = []
    for match in pattern.finditer(page):
        raw = html.unescape(match.group("json")).replace("&quot;", '"')
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        patent = item.get("patent") or item
        pubnum = patent.get("publication_number") or patent.get("publicationNumber") or ""
        record = Record(
            document_type="patent",
            title=clean_text(patent.get("title")),
            source_database="Google Patents",
            source_url=f"https://patents.google.com/patent/{pubnum}/en" if pubnum else final_url,
            authors_or_inventors=[
                clean_text(x)
                for x in (patent.get("inventor") or patent.get("inventors") or [])
            ],
            assignee=[
                clean_text(x)
                for x in (patent.get("assignee") or patent.get("assignees") or [])
            ],
            year=(patent.get("publication_date") or patent.get("publicationDate") or "")[:4],
            publication_date=patent.get("publication_date") or patent.get("publicationDate") or "",
            patent_number=pubnum,
            abstract=clean_text(patent.get("abstract") or patent.get("snippet")),
            oa_status="public",
            fulltext_candidates=[f"patents-html:{pubnum}"] if pubnum else [],
        )
        if record.title:
            records.append(record)
        if len(records) >= limit:
            break
    if not records:
        for match in re.finditer(
            r'href="(?P<href>/patent/(?P<num>[^/]+)/en[^"]*)"[^>]*>(?P<title>.*?)</a>',
            page,
            re.I | re.S,
        ):
            number = match.group("num")
            record = Record(
                document_type="patent",
                title=clean_text(match.group("title")) or number,
                source_database="Google Patents",
                source_url=urllib.parse.urljoin("https://patents.google.com/", match.group("href")),
                patent_number=number,
                year="",
                oa_status="public",
                fulltext_candidates=[f"patents-html:{number}"],
            )
            if record.title:
                records.append(record)
            if len(records) >= limit:
                break
    return records


def fetch_pmc_pdf(pmcid: str) -> str:
    base = "https://pmc-oa-opendata.s3.amazonaws.com"
    listing_data, _, _ = http_get(
        base + "/?" + urllib.parse.urlencode(
            {"list-type": "2", "prefix": f"{pmcid}.", "delimiter": "/"}
        ),
        accept="application/xml,text/xml,*/*",
    )
    versions = []
    xml_text = listing_data.decode("utf-8", errors="replace")
    for version, number in re.findall(r"<Prefix>(PMC\\d+\\.(\\d+))/</Prefix>", xml_text):
        versions.append((int(number), version))
    if not versions:
        raise RuntimeError("PMCID not present in PMC OA cloud dataset")
    version = sorted(versions)[-1][1]
    metadata = get_json(f"{base}/metadata/{version}.json")
    pdf_url = metadata.get("pdf_url") or ""
    match = re.match(r"s3://pmc-oa-opendata/([^?]+)", pdf_url)
    if not match:
        raise RuntimeError("PMC OA metadata has no PDF")
    return f"{base}/{match.group(1)}"


def unpaywall_candidates(doi: str) -> list[str]:
    email = os.getenv("UNPAYWALL_EMAIL")
    if not doi or not email:
        return []
    payload = get_json(
        "https://api.unpaywall.org/v2/"
        + urllib.parse.quote(doi, safe="/")
        + "?"
        + urllib.parse.urlencode({"email": email})
    )
    urls = []
    for location in payload.get("oa_locations", []):
        for key in ("url_for_pdf", "url"):
            if location.get(key):
                urls.append(location[key])
        for key in ("url_for_pdf", "url_for_landing_page", "url"):
            match = re.search(
                r"pmc\.ncbi\.nlm\.nih\.gov/articles/(PMC\d+)",
                location.get(key) or "",
                re.I,
            )
            if match:
                urls.append("pmc:" + match.group(1).upper())
    best = payload.get("best_oa_location") or {}
    if best.get("url_for_pdf"):
        urls.insert(0, best["url_for_pdf"])
    return list(dict.fromkeys(urls))


def resolve_patent(record: Record) -> tuple[list[str], list[str]]:
    number = record.patent_number
    if not number:
        return [], ["Patent number is missing"]
    data, _, _ = http_get(record.source_url, accept="text/html,*/*")
    page = data.decode("utf-8", errors="replace")
    errors: list[str] = []
    pdf_urls = re.findall(
        r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]+content=["\']([^"\']+)',
        page,
        re.I,
    )
    if not pdf_urls:
        pdf_urls = re.findall(
            r'https://patentimages\\.storage\\.googleapis\\.com/[^"\']+\\.pdf',
            page,
            re.I,
        )
    if not pdf_urls:
        errors.append("No public PDF link found")
    return list(dict.fromkeys(pdf_urls)), errors


def validate_download(path: Path, expected: str) -> bool:
    if not path.exists() or path.stat().st_size < 512:
        return False
    head = path.read_bytes()[:4096]
    if expected == "pdf":
        return head.startswith(b"%PDF")
    lowered = head.lower()
    if expected == "html":
        return b"<html" in lowered or b"<!doctype" in lowered
    return True


def download_record(record: Record, output_dir: Path) -> Record:
    record.retrieved_at = utc_now()
    candidates = list(record.fulltext_candidates)
    for marker in list(candidates):
        if marker.startswith("pmc:"):
            try:
                candidates.append(fetch_pmc_pdf(marker.split(":", 1)[1]))
            except Exception as exc:
                record.failure_reason += f"PMC OA: {exc}; "
    if record.document_type == "paper" and record.doi:
        try:
            candidates.extend(unpaywall_candidates(record.doi))
        except Exception as exc:
            record.failure_reason += f"Unpaywall: {exc}; "
    if record.document_type == "patent":
        try:
            patent_candidates, patent_errors = resolve_patent(record)
            candidates.extend(patent_candidates)
            if patent_errors:
                record.failure_reason += "; ".join(patent_errors) + "; "
        except Exception as exc:
            record.failure_reason += f"Patent page: {exc}; "

    candidates = list(dict.fromkeys(x for x in candidates if x and not x.startswith("pmc:")))
    for candidate in candidates:
        if candidate.startswith("patents-html:"):
            number = candidate.split(":", 1)[1]
            url = f"https://patents.google.com/patent/{number}/en"
            expected = "html"
        else:
            url = candidate
            expected = "pdf" if ".pdf" in url.lower() else "html"
        try:
            data, content_type, final_url = http_get(url, accept="application/pdf,text/html,*/*")
            if "pdf" in content_type or data.startswith(b"%PDF"):
                expected = "pdf"
            elif expected == "pdf":
                expected = "html"
            if expected == "html" and record.document_type != "patent":
                raise RuntimeError("HTML landing page is not accepted as paper/report full text")
            if expected == "html" and record.document_type == "patent":
                lower_page = data[:2_000_000].lower()
                if len(data) < 10_000 or b"claims" not in lower_page or b"description" not in lower_page:
                    raise RuntimeError("patent HTML lacks claims/description full text")
            suffix = ".pdf" if expected == "pdf" else ".html"
            filename = safe_filename(
                f"{record.document_type}_{record.year}_{record.title}",
                record.record_id or "document",
            ) + suffix
            path = output_dir / filename
            path.write_bytes(data)
            if not validate_download(path, expected):
                path.unlink(missing_ok=True)
                raise RuntimeError(f"downloaded artifact failed {expected} validation")
            record.fulltext_status = "downloaded"
            record.fulltext_url = final_url
            record.local_path = str(path)
            record.sha256 = hashlib.sha256(data).hexdigest()
            return record
        except Exception as exc:
            record.failure_reason += f"{url}: {exc}; "
    record.fulltext_status = "not_available"
    if not record.failure_reason:
        record.failure_reason = "No lawful full-text route was found"
    return record


def deduplicate(records: list[Record]) -> list[Record]:
    seen: dict[str, Record] = {}
    title_seen: dict[str, str] = {}
    for record in records:
        key = (
            record.doi.lower()
            or record.patent_number.lower()
            or record.report_number.lower()
            or ""
        )
        title_key = normalize_title(record.title)
        if key and key in seen:
            existing = seen[key]
            existing.fulltext_candidates = list(
                dict.fromkeys(existing.fulltext_candidates + record.fulltext_candidates)
            )
            existing.abstract = existing.abstract or record.abstract
            continue
        if not key and title_key in title_seen:
            existing = seen[title_seen[title_key]]
            existing.fulltext_candidates = list(
                dict.fromkeys(existing.fulltext_candidates + record.fulltext_candidates)
            )
            existing.abstract = existing.abstract or record.abstract
            continue
        record.finalize_id()
        seen[record.record_id] = record
        if title_key:
            title_seen[title_key] = record.record_id
    return list(seen.values())


def relevance_score(query: str, record: Record) -> float:
    query_tokens = {
        token
        for token in re.findall(r"[a-z0-9]+", query.lower())
        if len(token) > 2
        and token
        not in {
            "and",
            "the",
            "for",
            "with",
            "from",
            "into",
            "health",
            "risk",
            "study",
        }
    }
    title = normalize_title(record.title)
    text = normalize_title(record.abstract)
    score = 0.0
    for token in query_tokens:
        if token in title:
            score += 5.0
        elif token in text:
            score += 1.0
    normalized_query = " ".join(normalize_title(query).split())
    if normalized_query and normalized_query in title:
        score += 15.0
    return score


def record_to_row(record: Record) -> dict[str, str]:
    return {
        "record_id": record.record_id,
        "document_type": record.document_type,
        "title": record.title,
        "authors_or_inventors": "; ".join(record.authors_or_inventors),
        "assignee": "; ".join(record.assignee),
        "year": record.year,
        "publication_date": record.publication_date,
        "venue": record.venue,
        "doi": record.doi,
        "patent_number": record.patent_number,
        "report_number": record.report_number,
        "source_database": record.source_database,
        "source_url": record.source_url,
        "oa_status": record.oa_status,
        "license": record.license,
        "fulltext_status": record.fulltext_status,
        "fulltext_url": record.fulltext_url,
        "local_path": record.local_path,
        "sha256": record.sha256,
        "failure_reason": record.failure_reason,
        "retrieved_at": getattr(record, "retrieved_at", ""),
    }


def write_csv(path: Path, records: list[Record]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for record in sorted(records, key=lambda r: (r.document_type, r.year, r.title)):
            writer.writerow(record_to_row(record))


def search_sources(
    query: str,
    types: set[str],
    limit: int,
    year_from: str,
    year_to: str,
) -> tuple[list[Record], dict[str, str]]:
    records: list[Record] = []
    errors: dict[str, str] = {}
    tasks: list[tuple[str, Any]] = []
    if "paper" in types:
        tasks.extend(
            [
                ("OpenAlex", lambda: openalex_search(query, limit, year_from, year_to)),
                ("Crossref", lambda: crossref_search(query, limit, year_from, year_to)),
                ("Europe PMC", lambda: europepmc_search(query, limit, year_from, year_to)),
                ("arXiv", lambda: arxiv_search(query, limit)),
            ]
        )
    if "report" in types:
        tasks.extend(
            [
                ("OSTI", lambda: osti_search(query, limit)),
                ("NASA NTRS", lambda: ntrs_search(query, limit)),
                ("World Bank Documents", lambda: worldbank_search(query, limit)),
            ]
        )
    if "patent" in types:
        tasks.append(("Google Patents", lambda: google_patents_search(query, limit)))

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(tasks) or 1) as executor:
        future_map = {executor.submit(fn): name for name, fn in tasks}
        for future in concurrent.futures.as_completed(future_map):
            name = future_map[future]
            try:
                records.extend(future.result())
            except Exception as exc:
                errors[name] = str(exc)
    return records, errors


def command_run(args: argparse.Namespace) -> int:
    types = {item.strip().lower() for item in args.types.split(",") if item.strip()}
    invalid = types - {"paper", "patent", "report"}
    if invalid:
        raise SystemExit(f"Unsupported types: {', '.join(sorted(invalid))}")
    outdir = Path(args.outdir).expanduser().resolve()
    fulltext_dir = outdir / "全文"
    fulltext_dir.mkdir(parents=True, exist_ok=True)

    records, source_errors = search_sources(
        args.query,
        types,
        args.max_per_type,
        args.year_from,
        args.year_to,
    )
    records = deduplicate(records)
    records = sorted(
        records,
        key=lambda record: (
            -relevance_score(args.query, record),
            -(int(record.year) if record.year.isdigit() else 0),
            record.title,
        ),
    )
    if len(records) > args.max_total:
        records = records[: args.max_total]

    if not args.metadata_only:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = [
                executor.submit(download_record, record, fulltext_dir)
                for record in records
            ]
            records = [future.result() for future in futures]

    with_fulltext = [
        r for r in records if r.fulltext_status == "downloaded" and Path(r.local_path).exists()
    ]
    fulltext_ids = {r.record_id for r in with_fulltext}
    without_fulltext = [r for r in records if r.record_id not in fulltext_ids]
    write_csv(outdir / "全部文献.csv", records)
    write_csv(outdir / "有全文.csv", with_fulltext)
    write_csv(outdir / "无全文.csv", without_fulltext)

    export_records = []
    for record in records:
        item = record_to_row(record)
        item["abstract"] = record.abstract
        item["fulltext_candidates"] = record.fulltext_candidates
        export_records.append(item)
    (outdir / "结构化清单.json").write_text(
        json.dumps(export_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (outdir / "下载失败诊断.json").write_text(
        json.dumps(
            {
                "source_errors": source_errors,
                "records": [
                    {
                        "record_id": r.record_id,
                        "title": r.title,
                        "document_type": r.document_type,
                        "failure_reason": r.failure_reason,
                    }
                    for r in without_fulltext
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    summary = {
        "query": args.query,
        "types": sorted(types),
        "records": len(records),
        "with_fulltext": len(with_fulltext),
        "without_fulltext": len(without_fulltext),
        "source_errors": source_errors,
        "completed_at": utc_now(),
        "output_dir": str(outdir),
    }
    (outdir / "run_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Search, retrieve, and export structured inventories")
    run.add_argument("--query", required=True)
    run.add_argument("--types", default="paper,patent,report")
    run.add_argument("--year-from", default="")
    run.add_argument("--year-to", default="")
    run.add_argument("--max-per-type", type=int, default=15)
    run.add_argument("--max-total", type=int, default=120)
    run.add_argument("--workers", type=int, default=6)
    run.add_argument("--outdir", required=True)
    run.add_argument("--metadata-only", action="store_true")
    run.set_defaults(func=command_run)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
