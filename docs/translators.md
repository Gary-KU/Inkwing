# 选一个适合你的翻译器

[中文使用说明](../README.zh-CN.md) · [English](../README.md) · [下载 v1.3.0](https://github.com/Gary-KU/Inkwing/releases/tag/v1.3.0) · [软件架构与实测](architecture.md)

想用英文界面时，到浮条「···」→「Language / 界面语言」选 English，退出翻译并重新启动。此设置不会改变翻译方向。

从翻译浮条打开 **「···」→「翻译引擎」**。单次和实时翻译共用这项选择，`Alt + C` 的代码解读单独配置。翻译器收到的是本机识别出的文字，截图留在电脑上。

| 你在做什么 | 建议选择 | 文字会发到哪里 |
| --- | --- | --- |
| 看英文界面、错误提示和短句，希望响应快 | 安装中英离线包，选「仅本机翻译」 | 本地词条或随包模型。失败时停在本机 |
| 阅读一般网页，希望服务故障时能自动切换 | 「自动切换」 | 除本地命中外，可发给 Google、Mozhi 转发服务和 MyMemory |
| 只允许一家在线服务处理 | 固定 Google、Mozhi 或 MyMemory | 只走选中的在线线路 |
| 对照不同大模型翻译论文、技术文档 | 「接入翻译器…」→ Ollama | 墨翎只连接电脑上的 Ollama。需自行确认运行的是本地模型 |
| 公司有自己的翻译网关 | 「接入翻译器…」→ OpenAI 兼容或 LibreTranslate | 只发给填写的接口，网关后续如何处理由部署方决定 |
| 只需要把图中文字复制出来 | 「仅识别文字」 | 只在本机 OCR |

## 自动切换的三个服务怎么配合

旧版的两种自动模式都读作「自动切换」，无需手动迁移。**前两家都不可用时，MyMemory 也可能收到文字**。原先选中的固定引擎保持不变。对数据去向有要求时，先选择允许的固定线路或「仅本机翻译」，再框选内容。

1. 先查本地界面词条与当前进程的译文缓存。安装中英包后，可打开「本机优先」。本机处理不了时仍可联网。
2. 在线先试 Google 或 Mozhi，优先复用近期成功的线路，跳过冷却中的线路。Mozhi 是第三方转发服务 `mozhi.ducks.party`，上游也是 Google。
3. 「慢时并行发送」默认关闭。打开后，如果首选服务约 550 毫秒仍无结果，另一家也可能收到同一段文字。采用先返回的有效译文。
4. 只有两条主线路均失败或处于冷却期，且本批仍有时间时才试 MyMemory。**不会一开始就把同一段文字发给三家。** 限流、额度用尽或无响应都可能使本次请求在尝试所有服务前结束。

## 两种本地部署方式

### A · 安装轻量中英包

先安装 Windows x64 主程序。退出墨翎，双击[可选中英包](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-Offline-1.3.0-x64.exe)。重新打开墨翎，在「翻译引擎」选「仅本机翻译」。选择中英互译或明确指定方向。试着翻译一句英文和一句中文。

这个包包含英译中和中译英两套 OPUS-MT 权重。推理按需启动，没有单独的服务窗口，也无需开放监听端口。适合频繁框选，长句、专业缩写和中英混排仍需核对。支持在安装目录下运行 `.\CrowOverlay.exe --verify --offline --local-pack` 验证两个方向。

### B · 用本机 Ollama 运行翻译大模型

![墨翎接入翻译器窗口，选择 Ollama 和 TranslateGemma 4B](../packaging/translator-preview.png)

1. 安装并启动 [Windows 版 Ollama](https://ollama.com/download/windows)。打开「接入翻译器…」，选 **Ollama**。如果已经部署过模型，点「获取本机列表」即可。
2. 初次使用建议从 `translategemma:4b` 开始。查看 [Gemma 使用条款](https://ai.google.dev/gemma/terms)，确认磁盘空间后点击下载并确认。墨翎调用本机的 [Ollama 下载接口](https://docs.ollama.com/api/pull)，按文件显示下载进度与 Ollama 返回的校验状态。某个文件达到 100% 还可能有后续步骤，只有收到最终成功状态后才会提示完成。模型由 Ollama 管理，停止等待或卸载墨翎不会删除模型。
3. 点「试译示例」。只会提交固定句子 **The file is ready.**，并显示译文和请求耗时。试译不会更换正在使用的翻译器。
4. 确认后点「使用翻译器」。如果已有翻译选区，按钮会显示「使用并重译」，按下后会用新服务翻译当前选区。首次加载模型可能比后续请求慢。

| Ollama 模型 | 约下载量 | 选择建议 |
| --- | ---: | --- |
| `translategemma:4b` | 3.3 GB | 从这里开始，量一下电脑上的冷启动和连续翻译速度 |
| `translategemma:12b` | 8.1 GB | 在同一组难句上和 4B 对照，比较术语、否定和长句 |
| `translategemma:27b` | 17 GB | 有较充足的内存或显存时再试，先评估等待时间 |

下载量来自 [Ollama 模型库](https://ollama.com/library/translategemma)，会随版本变化。运行时还需要内存、上下文和系统开销。墨翎没有把大模型捆进安装包。也可直接运行 `ollama pull translategemma:4b`，完成后回来刷新列表。

墨翎通过 `127.0.0.1:11434` [读取模型列表](https://docs.ollama.com/api/tags)，再向 [聊天接口](https://docs.ollama.com/api/chat)提交文字。会过滤带云端标记和远端元数据的模型。自建别名、代理或模型服务仍需由部署者确认，回环地址本身无法保证服务不会转发。需要明确阻止联网回退时可用上面的 A 方案。

## 接入已有服务

| 类型 | 界面怎么填 | 接口约定 |
| --- | --- | --- |
| OpenAI 兼容 | 地址例如 `http://127.0.0.1:8080/v1`，也能填完整的 `/chat/completions` 路径。模型填服务器实际提供的 ID | 使用 [Chat Completions](https://platform.openai.com/docs/api-reference/chat/create)，非流式，读取 `choices[0].message.content`。可选密钥通过 Bearer 请求头发送 |
| LibreTranslate | 地址例如 `http://127.0.0.1:5000/translate`，无需模型名 | 按 [LibreTranslate 协议](https://docs.libretranslate.com/api/operations/translate/)发送 JSON，读取 `translatedText`。可选密钥放在请求体的 `api_key` 字段 |

本机示例端口只是占位地址，需要先启动相应服务。已有 [腾讯 Hy-MT2-7B GGUF](https://huggingface.co/tencent/Hy-MT2-7B-GGUF) 等权重的用户，可用自己部署的 Chat Completions 兼容服务器接入。应用识别名称中的 Hy-MT 和 TranslateGemma，使用对应的翻译提示。应用目前主要面向中文和英文，专用模型遇到自动方向时会根据目标语言推断另一种源语言。

- 远端地址必须使用 HTTPS，明文 HTTP 仅接受 `127.0.0.1`、`localhost`、`[::1]`。请填写最终地址，不带用户名、密码、查询参数或片段。请求不跟随重定向，不读取环境代理和 `.netrc`。
- 「记住配置」默认关闭。开启并应用后，只保存一套翻译配置到当前用户的 Windows 凭据管理器，和代码解读密钥分开。修改接口地址会清空输入框内的密钥。关闭开关并应用会清除已记住的翻译配置。若下次启动仍选中自定义模式，请重新配置或手动改选其他引擎。
- 自定义服务未配置、超时或报错时会显示提示，**不会把文字转交给内置在线引擎**。已发送的请求无法撤回，服务可能继续处理或计费。实时翻译会随画面变化再次请求，长文也可能分段提交。

## 怎样比较哪个模型适合你

用同一张截图、同一方向和相同选区对比。先确认 OCR 原文没有丢字，再分别记下第一次和连续三次的耗时。设置页试译的时间只包含该次服务调用，不能代表截图到上屏的全部耗时。

- `Do not disconnect power until verification is complete.` 检查否定和时间条件是否完整。
- `Set VBUS to 5 V and keep I_LIMIT below 1.5 A.` 检查标识符、单位和小数点。
- `The build passed, but the device failed to boot after the rollback.` 检查转折、事件顺序和技术用词。

短词和按钮优先看反应速度，整段文档更值得比较上下文、数字和术语是否准确。可以保留几段工作中常见的脱敏样例，换模型时再做同样的测试。
