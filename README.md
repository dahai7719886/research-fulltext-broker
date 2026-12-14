# Research Fulltext Broker

A Codex plugin package for lawful deep search and full-text acquisition across:

- scholarly papers and preprints;
- patents;
- technical reports.

It emits separate structured inventories for records with and without full text.

## Install in Codex

### From GitHub

Use **Settings -> Plugins -> Add -> Add plugin marketplace** and enter:

```text
dahai7719886/research-fulltext-broker
```

Git ref: `main`. Leave sparse paths empty.

### From a local checkout

Add the repository root as a local marketplace:

```text
C:\Users\87514\.agents\plugins\plugins\research-fulltext-broker
```

Do not select the inner `.agents\plugins` directory. Codex expects the
repository root and reads `.agents/plugins/marketplace.json` from it.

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
