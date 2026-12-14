# Research Fulltext Broker

A Codex plugin package for lawful deep search and full-text acquisition across:

- scholarly papers and preprints;
- patents;
- technical reports.

It emits separate structured inventories for records with and without full text.

## Requirements

- Codex desktop app or Codex CLI with plugin support.
- Python 3.11 or newer available as `python`.
- Internet access to the configured scholarly, patent and report sources.

## Install in Codex

### Recommended: install from GitHub

1. Open **Settings -> Plugins -> Add -> Add plugin marketplace**.
2. Enter:

   ```text
   dahai7719886/research-fulltext-broker
   ```

3. Set **Git ref** to:

   ```text
   main
   ```

4. Leave **Sparse paths** empty.
5. Click **Add marketplace**.
6. Open the added **Local Research Plugins** marketplace.
7. Select **Browse directory**, search for **Research Fulltext Broker**, and
   click the `+` or Install button.
8. Enable the plugin and click **Refresh** if Codex reports that skills need
   refreshing.
9. Restart Codex or start a new chat.

### Alternative: install from a local clone

```powershell
git clone git@github.com:dahai7719886/research-fulltext-broker.git
cd research-fulltext-broker
```

In Codex, choose **Add plugin marketplace -> local folder** and select the
cloned repository root. Do not select its inner `.agents\plugins` directory:
Codex expects the repository root and reads
`.agents/plugins/marketplace.json` from there.

After the marketplace loads, install and enable **Research Fulltext Broker**
from **Browse directory**.

## Example prompt

```text
使用 $research-fulltext-broker 深度检索“PFAS 暴露与健康风险”，
覆盖论文、专利和技术报告，时间范围 2021-2026。
有合法全文的下载，没有的保留在无全文清单。
输出字段：document_type、title、authors_or_inventors、assignee、
year、venue、doi、patent_number、report_number、source_database、
oa_status、license、fulltext_status、fulltext_url、local_path、
sha256、failure_reason。
```

## Optional retrieval configuration

Set these environment variables before starting Codex to improve DOI and
open-access resolution:

```powershell
$env:OPENALEX_MAILTO = "your-real-email@example.com"
$env:UNPAYWALL_EMAIL = "your-real-email@example.com"
```

`UNPAYWALL_EMAIL` is important: without it, Unpaywall cannot resolve publisher
or repository PDF copies.

## Output

The plugin writes:

- `全部文献.csv`
- `有全文.csv`
- `无全文.csv`
- `结构化清单.json`
- `下载失败诊断.json`
- `run_summary.json`
- `全文/`

Only a downloaded and validated artifact enters `有全文.csv`. Metadata,
abstracts, login pages and DOI landing pages are never treated as full text.

## Retrieval policy

The plugin uses lawful open-access copies, public patent documents, public
technical-report repositories, publisher-provided open PDFs, and
institution-authorized access. It does not use Sci-Hub, LibGen, shared
credentials, DRM circumvention, or authentication bypass.

## License

This project is licensed under the [MIT License](LICENSE).
