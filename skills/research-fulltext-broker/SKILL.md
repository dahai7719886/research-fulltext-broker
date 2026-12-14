---
name: research-fulltext-broker
description: Deep-search scholarly papers, patents and technical reports, acquire lawful full text, and export separate structured inventories for records with and without full text. Use for batch literature acquisition, prior-art searches, report collection, or requests to download every legally obtainable original and report failures clearly.
---

# Research Fulltext Broker

Use the bundled script for deterministic search, retrieval, deduplication, and
inventory generation.

## Inputs

- Research question, keywords, exact title, DOI, patent number, or report number.
- Optional document types: `paper`, `patent`, `report`.
- Optional year range.
- A user-approved output directory.

## Run

From this skill directory:

```bash
python scripts/research_fulltext.py run \
  --query "QUERY" \
  --types paper,patent,report \
  --max-per-type 20 \
  --outdir "OUTPUT_DIR"
```

Add `--year-from YYYY --year-to YYYY` when the user specifies a time range.

For exact identifiers, repeat `--identifier DOI_OR_PATENT_OR_REPORT_ID`.

## Required output

The script writes:

- `全部文献.csv`
- `有全文.csv`
- `无全文.csv`
- `结构化清单.json`
- `下载失败诊断.json`
- `全文/`

## Rules

- Use lawful open-access copies, public patent documents, public report
  repositories, publisher-provided open PDFs, and institution-authorized
  access only.
- Never use Sci-Hub, LibGen, credential sharing, DRM circumvention, or other
  unauthorized copies.
- Never present metadata or an abstract as full text.
- A record belongs in `有全文.csv` only after a local full-text artifact was
  downloaded and passed basic validation.
- Preserve failed records in `无全文.csv` with the attempted sources and a
  concrete lawful next step.
- Do not silently omit a source failure.
- Report counts from `run_summary.json` and link the generated files.

## Environment

Optional environment variables:

- `OPENALEX_MAILTO`: polite-pool email for OpenAlex/Crossref.
- `UNPAYWALL_EMAIL`: enables Unpaywall DOI resolution.
