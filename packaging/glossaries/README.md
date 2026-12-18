# Inkwing glossaries · 墨翎术语包

Use these packs for English to Simplified Chinese. To import a shared pack, open its JSON file, save the raw file, then choose **Import** in Inkwing’s glossary settings.

这些词库用于英译简中。要导入分享的词库，打开对应的 JSON，下载原始文件，再到墨翎的术语设置中选择「导入」。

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
