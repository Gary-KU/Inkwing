# Inkwing glossaries · 墨翎术语包

Use these packs for English to Simplified Chinese. In Inkwing’s glossary settings, choose **Import** and select a local UTF-8 JSON, CSV or TSV file.

这些词库用于英译简中。在墨翎的术语设置中选择「导入」，可以打开本机的 UTF-8 JSON、CSV 或 TSV 文件。

| Pack · 词库 | Examples · 词条例子 |
| --- | --- |
| [Brands and places · 品牌与地名](names.json) | InnoCentre KLT, Microsoft Copilot, Science Park |
| [Business English · 商务英语](business.json) | Register Here, no-fluff, workflow automation |
| [Software development · 软件开发](software.json) | Linux, Git, dependency injection |
| [Electronics · 电子工程](electronics.json) | PCB, MOSFET, impedance matching |
| [Embedded systems · 嵌入式开发](embedded.json) | GPIO, device tree, watchdog timer |
| [Artificial intelligence · 人工智能](ai.json) | LLM, context window, reasoning effort |
| [Academic research · 学术科研](research.json) | peer review, confidence interval, ablation study |

## Make a pack · 制作词库

Save a UTF-8 JSON file with a short name and a list of terms. Use a string for a fixed translation or JSON `null` to keep the source spelling.

将词库保存为 UTF-8 编码的 JSON 文件。用 `name` 给词库命名，在 `terms` 里逐条填写英文原词。要指定译法就填写中文，要保留原文就填不带引号的 `null`。

```json
{
  "version": 1,
  "name": "工作坊",
  "terms": [
    {"source": "InnoCentre KLT", "target": null},
    {"source": "Register Here", "target": "立即报名"}
  ]
}
```

Prefer specific phrases such as `device tree` over ambiguous words such as `tree`. Keep each entry on one line and use plain text. Before sharing, remove private names, client data, access keys and internal addresses.

优先收录含义明确的短语。例如，`device tree` 可译为「设备树」，单独的 `tree` 还可能出现在其他语境中。词条只写单行纯文本。公开分享前，请移除隐私人名、客户资料、密钥和内网地址。

## CSV and TSV · 表格词库

Use UTF-8, with or without a BOM. Include named columns `source` and `target`, or supply two columns in that order without a header. Other named columns are ignored. An empty target keeps the source spelling. Quote CSV fields containing a comma. Every term and its translation must fit on one line.

表格使用 UTF-8，可带 BOM。表头要有 `source` 和 `target` 两列，或者省略表头，按原词、译法的顺序填写双列。带表头时会忽略其他列。译法留空表示保留原文。CSV 的字段包含逗号时，用双引号包住。词条和译法均须使用单行纯文本。

```csv
source,target
device tree,设备树
Vulkan,
```

Each pack can contain up to 10,000 entries and be up to 8 MiB. Imported and personal entries together are limited to 30,000. Inkwing previews the import, then saves it in its existing v1 format when you apply the changes.

每个词库最多 10,000 条、8 MiB。导入词条和个人词条合计最多 30,000 条。墨翎先预览导入内容，应用时以现有 v1 格式保存。
