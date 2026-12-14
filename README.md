# Research Fulltext Broker

A Codex plugin package for lawful deep search and full-text acquisition across:

- scholarly papers and preprints;
- patents;
- technical reports.

It emits separate structured inventories for records with and without full text.

## Install locally in Codex

Create this personal marketplace entry:

`C:\Users\87514\.agents\plugins\marketplace.json`

```json
{
  "name": "local-research-plugins",
  "interface": {
    "displayName": "Local Research Plugins"
  },
  "plugins": [
    {
      "name": "research-fulltext-broker",
      "source": {
        "source": "local",
        "path": "./plugins/research-fulltext-broker"
      },
      "policy": {
        "installation": "AVAILABLE",
        "authentication": "ON_INSTALL"
      },
      "category": "Research"
    }
  ]
}
```

Copy this plugin folder to:

```text
C:\Users\87514\.codex\plugins\research-fulltext-broker
```

Then restart Codex and install it from the **Local Research Plugins**
marketplace.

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
