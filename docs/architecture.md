# 墨翎 · Inkwing 架构与性能

[中文使用说明](../README.zh-CN.md) · [English](../README.md) · [更新日志](../CHANGELOG.md) · [翻译器配置](translators.md) · [离线基准](#离线基准)

这里按 v1.3.0 代码说明应用边界。入口规模、轮询对比和离线耗时保留 v1.2.0 的历史记录，便于复测。先看三个日常操作。

| 操作 | 决定结果的机制 |
| --- | --- |
| 连按 `Alt+C`、`Alt+X` | 按 Windows 记录的输入时间判断哪次操作更新。旧界面释放桌面后，新界面才开始接收拖选。 |
| 重选刚看过的文字 | 相同像素可以复用上一次识别。相同文字能否复用译文，还要看语言、引擎和本机优先策略。 |
| 选择「仅本机翻译」或「自定义翻译器」 | 这两条路径各自独立。服务不可用时显示错误，均不会把待译文字交给内置在线备用服务。 |

## v1.3.0 的职责边界

| 开发时要改什么 | 应该看哪里 | 需要保持的约定 |
| --- | --- | --- |
| 滚轮锁定和双击结束 | [wheel.py](../crow_overlay_app/platform/wheel.py) 的 `WheelLock` 与 `InlineClick` | Windows 钩子线程仅处理输入，窗口操作留给 Tk 主线程 |
| 浮条淡入淡出和自动隐藏 | [immersive.py](../crow_overlay_app/ui/immersive.py) 的 `Fade`、`AutoHide` 和 `near` | 调度和取消动画都在 Tk 线程上进行。选区外的磨砂由 [inline.py](../crow_overlay_app/ui/inline.py) 的 `Focus` 绘制 |
| 选区、面板和按钮 | [geometry.py](../crow_overlay_app/ui/geometry.py) 计算面板位置，[tool_layout.py](../crow_overlay_app/ui/tool_layout.py) 计算按钮矩形 | 绘制和点击使用相同的缩放边界 |
| 设置窗口 | [ReaderSettings](../crow_overlay_app/ui/reader_settings.py) 与 [TranslatorSettings](../crow_overlay_app/ui/translator.py) 共用 [InsetForm](../crow_overlay_app/ui/forms.py) | 复用表单行、密钥遮挡和截图保护。两类服务的地址、授权和凭据各自管理 |
| 原位提示浮条 | [hud.py](../crow_overlay_app/ui/hud.py) 的 `InlineHUD` 呈现状态，[profiles.py](../crow_overlay_app/code_reader/profiles.py) 管理 `hud_id`、`hud_enabled`、`set_hud` | 原位授权对应确认过的服务和模型 |
| 引擎路由 | [engine.py](../crow_overlay_app/translate/engine.py) 的 `OCR_ONLY` 与 `OFFLINE_PACK` | 前者只提取文字，后者在本机翻译。持久化值仍为「仅识别文字」和「仅本机翻译」 |
| 语言与显示偏好 | [language.py](../crow_overlay_app/config/language.py)、[english.py](../crow_overlay_app/config/english.py) 与 [preferences.py](../crow_overlay_app/ui/preferences.py) | 在载入界面前选定语言。命令行 `--lang=zh` 或 `--lang=en` 只覆盖当前启动，不改写已保存的偏好 |

两个程序沿用 `HKCU\Software\CrowOverlay` 的偏好、Windows 凭据目标前缀和既有启动路径。解读窗口的唤醒与框选事件由 [shortcut.py](../crow_overlay_app/platform/shortcut.py) 定义，翻译窗口的唤醒事件由 [hotkeys.py](../crow_overlay_app/platform/hotkeys.py) 定义。更换产品显示名称或界面语言不会改变进程间事件名。

## 从 v1.1.7 到 v1.2.0 的五阶段重构

| 可直接核对的项目 | v1.1.7 | v1.2.0 |
| --- | ---: | ---: |
| [翻译启动文件](https://github.com/Gary-KU/Inkwing/blob/v1.1.7/crow_overlay.pyw) | 1,350 行 | [17 行](https://github.com/Gary-KU/Inkwing/blob/v1.2.0/crow_overlay.pyw) |
| [解读启动文件](https://github.com/Gary-KU/Inkwing/blob/v1.1.7/crow_code.pyw) | 1,132 行 | [6 行](https://github.com/Gary-KU/Inkwing/blob/v1.2.0/crow_code.pyw) |
| 单元测试文件 | 5 | 37 |
| 以 `test_` 开头的测试函数和方法 | 48 | 247 |

行数包含空行与注释。在 v1.2.0 中，两个启动文件只负责选择入口，原先的功能迁到下文的六个包中。测试数量按两个版本中 `test_*.py` 的定义统计。v1.2.0 在 Windows 上实际运行了全部 247 项。另外还有启动真实窗口的冒烟验证和独立的离线基准。测试数无法代替分支覆盖率。

### 五次可以独立审阅的重构

| 提交 | 目标 | 对维护者的影响 |
| --- | --- | --- |
| [阶段 1 · `ca89cc3`](https://github.com/Gary-KU/Inkwing/commit/ca89cc3c950722e18511560081828f50f522c76c) | 保留两个启动入口 | 把实现迁入应用包，解读模块可单独导入，导入不会启动 Tk 主循环。 |
| [阶段 2 · `a051cf0`](https://github.com/Gary-KU/Inkwing/commit/a051cf015deb2ca6c142eeb06412e0b15511ee2f) | 收拢平台依赖 | Win32、Tesseract、注册表和模型预设集中维护。Windows 句柄、数据类型和资源释放方式无需各窗口分别定义。 |
| [阶段 3 · `0ff9f42`](https://github.com/Gary-KU/Inkwing/commit/0ff9f420c6ad2876c18709063d6befc2b53012d9) | 拆开状态和后台任务 | 窗口负责交互，会话记录当前选区，工作线程处理带取消令牌的任务。离线冒烟验证有了单独入口。 |
| [阶段 4 · `9c578e9`](https://github.com/Gary-KU/Inkwing/commit/9c578e9d9d64c58268a8c358a940635b374b59cf) | 统一绘制和交互 | 尺寸和配色来自同一套主题参数。高 DPI 缩放后的按钮边界同时用于绘制和命中测试，切换主题无需重建整个编辑区。 |
| [阶段 5 · `590fa49`](https://github.com/Gary-KU/Inkwing/commit/590fa494cd278231a1f01d0a52340d2e4d7d512f) | 把接口变成可检查的约定 | 为关键接口补充类型和说明，统一格式，在打包后的程序上重跑离线验证。 |

例如，新增一个兼容翻译服务时，协议和响应校验集中在 [custom.py](../crow_overlay_app/translate/custom.py)，界面只传递不可变的服务配置。请求失败、取消和切换服务可在本机用[回环 HTTP 测试](../tests/test_translator_http.py)与[会话切换测试](../tests/test_translator_switch.py)检查，无需改动全局热键、OCR 或桌面图层。

## 模块与运行边界

[翻译入口](../crow_overlay.pyw)按启动参数分派到翻译、解读或校验程序。[解读入口](../crow_code.pyw)仍可单独启动。导入入口文件不会打开窗口，测试可以独立加载业务模块。

| 包 | 负责的工作 | 关键入口 |
| --- | --- | --- |
| `config` | 读写当前 Windows 用户的首选项，解析服务配置，保留已有设置 | [settings.py](../crow_overlay_app/config/settings.py) |
| `platform` | 延迟绑定 Win32 API，管理热键、命名事件、窗口、输入与凭据 | [win32.py](../crow_overlay_app/platform/win32.py)、[shortcut.py](../crow_overlay_app/platform/shortcut.py) |
| `ocr` | 在本机调用 Tesseract。翻译保留行框，代码识别保留缩进和行序 | [translation.py](../crow_overlay_app/ocr/translation.py)、[code.py](../crow_overlay_app/ocr/code.py) |
| `translate` | 管理会话、任务取消、段落合并、服务选择和模型进程 | [session.py](../crow_overlay_app/translate/session.py)、[workers.py](../crow_overlay_app/translate/workers.py) |
| `code_reader` | 管理解读任务、本地提示、流式结果和行号映射 | [controller.py](../crow_overlay_app/code_reader/controller.py)、[annotations.py](../crow_overlay_app/code_reader/annotations.py) |
| `ui` | 管理 Tk 生命周期、桌面遮罩、窗口布局、控件和图层绘制 | [overlay.py](../crow_overlay_app/ui/overlay.py)、[reader.py](../crow_overlay_app/ui/reader.py) |

翻译与代码解读可分别运行在两个进程中，各有自己的 Tk 主线程。热键监听线程传递按键和请求编号，后台任务传递数据或 Pillow 图像。**更新控件、创建 `ImageTk.PhotoImage` 和操作窗口都由创建窗口的 Tk 主线程完成。** 跨进程协调使用 Windows 会话内的命名对象。

## 从框选到原位译文

```mermaid
flowchart TD
    A["Alt+X 单次或 Alt+Shift+X 实时"] --> B["Tk 取得框选权，显示选区"]
    B --> C["松手后撤下框选层，截取选区"]
    C --> D["OCR 工作线程识别或复用上次行框"]
    D --> E["发布原文预览"]
    E --> F{"仅识别文字？"}
    F -->|是| G["原文结果"]
    F -->|否| H["按版面分段，按所选引擎翻译"]
    H --> I["Pillow 在本机生成原位图层与分页"]
    G --> J{"选区、任务编号和框选权仍有效？"}
    I --> J
    J -->|否| K["丢弃过期结果"]
    J -->|是| L["Tk 显示原文、原位译文、双语或卡片"]
```

1. **框选与截图。** [选区控制器](../crow_overlay_app/ui/selection.py)依次进入 `waiting`、`pick`、`run`。框选时，提示条允许鼠标穿透到选区画布。检测到其他可交互窗口遮挡时重新置顶。即使用户开启「截图时保留翻译」，[内部取图](../crow_overlay_app/ui/windows.py)也会临时将相交的浮层排除在采集之外，取图后恢复，避免实时翻译反复读到自己的译文。
2. **识别与取消。** 提交时复制选区图像，按任务保存方向、引擎和适用的自定义配置。一个 OCR 线程和两个翻译工作线程在无任务时等待条件变量。识别和翻译各自只保留最新的待处理任务。新任务取消旧令牌，旧请求即使稍后返回，也要经过发布检查和 Tk 侧的会话检查。已经发出的 HTTP 请求无法撤回。
3. **段落与回排。** [段落模块](../crow_overlay_app/translate/paragraph.py)参考行间距、缩进、栏位和标点合并连续正文，减少逐行请求。译文行数变化时按块回排。[原位绘制](../crow_overlay_app/ui/projection.py)参考文字周围的背景、字号和对比度，尽量保留原有分隔符。长文可在选区内翻页。图层无法放下时仍可用卡片阅读全文。照片、纹理和复杂多栏页面可能出现修补痕迹或错行。
4. **实时更新。** 持续框选期间比较最大为 640 × 400 的灰度缩略图。最大像素差小于 22 时视为未变化，通常隔 650 毫秒再检查。等待服务恢复时，同一画面隔 1.5 秒检查重试时间。出现新画面就清除上一帧的识别快照，避免切换引擎时误发旧文字。很细微的变化可能被缩略图过滤。

## Alt+C 与 Alt+X 如何交接选区

[CaptureSwitch](../crow_overlay_app/platform/shortcut.py)分别处理两件事。**请求编号决定谁应当显示，桌面互斥量决定谁现在可以显示。** 以下展示 `Alt+C` 已进入框选，随后按下 `Alt+X` 的情况。

```mermaid
sequenceDiagram
    participant C as 解读进程
    participant S as CaptureSwitch
    participant X as 翻译进程
    C->>S: Alt+C 携带输入时间 t1
    S-->>C: 代码请求编号 C1
    C->>S: 取得 Screen，开始拖选
    X->>S: Alt+X 携带较新的输入时间 t2
    S-->>X: 翻译请求编号 X2
    X->>S: 尝试取得 Screen，不阻塞 Tk
    S-->>X: 暂被占用，稍后重试
    C->>S: 核对当前编号
    S-->>C: X2 已取代 C1
    C->>C: 取消相关任务，撤下框选与行尾提示
    C->>S: 释放 Screen
    X->>S: 再次核对 X2 并取得 Screen
    X->>X: 显示翻译选区
```

- 共享内存共 8 字节，保存 32 位输入时间和 32 位请求编号。编号最低位区分代码与翻译，其余位标识先后。命名互斥量 `Write` 串行化写入。
- 热键使用 Windows 消息时间 `MSG.time`。比较近期请求时考虑 32 位时钟回绕。即使较早的 `Alt+C` 消息被延迟处理，也不会因后到而抢回较新的 `Alt+X`。同一毫秒的请求按写入顺序决定。
- Tk 线程以零超时尝试获取 `Screen`，忙时约 10 毫秒后重试。交接时撤掉旧框选和桌面提示，保留解读窗口中的源码。解读预览和最终结果出队时再次核对请求。
- [鼠标处理](../crow_overlay_app/platform/wheel.py)将滚轮锁定与双击结束分开。允许滚动时仍可双击原位译文框结束。手势要匹配当前选区、目标窗口和系统双击阈值，旧手势不能结束新会话。双击卡片正文仍为复制。

## 翻译请求会去哪里

[引擎选择](../crow_overlay_app/translate/engine.py)与[请求调度](../crow_overlay_app/translate/transport.py)分开。OCR 在电脑上完成。翻译服务接收待译文字和必要的请求参数，截图留在本机。

| 模式 | 请求路径与失败处理 |
| --- | --- |
| 仅识别文字 | OCR 线程直接返回原文，不等待模型或网络。 |
| 仅本机翻译 | 先匹配本地词条，再尝试中英双向离线包。包缺失、模型异常或语言不支持时提示原因。 |
| 自动切换 | 先查本地词条。开启「本机优先」后可尝试离线包。需要联网时按可用性选择 Google、Mozhi · Google 和 MyMemory。两个旧自动模式均读取为「自动切换」。 |
| 固定在线引擎 | 只使用所选服务。Google 有两个请求入口，Mozhi 使用 Google 翻译后端。 |
| 自定义翻译器 | 仅访问用户指定的 Ollama、OpenAI 兼容服务或 LibreTranslate。配置缺失时提示配置，不加入自动切换。 |

### 自动切换、超时和限流

- 调度器跳过冷却中的入口，优先复用近期成功的可用主线路。用户开启「慢时并行发送」后，若主线路约 550 毫秒仍未完成，Google 与 Mozhi 可能同时收到相同文字，先返回的有效译文生效。MyMemory 排在最后，前两家失败或处于冷却期且仍有等待时间时才尝试。
- 内置在线服务每批约 **6.5 秒**没有进展就停止等待。成功完成一个非末尾片段可延长等待窗口。长文可能分多个批次，整次翻译耗时可以高于 6.5 秒。
- HTTP 429 或服务明确返回的限流信息显示「服务限流」。确认用量耗尽显示「额度已用完」。两者通常冷却 60 秒，临时连接错误通常冷却 6 秒。失败原因可组合显示，重试参考最早可恢复时间。
- 内置和自定义请求分别使用独立的调度器，每个最多同时执行 4 个服务尝试。这样自定义模型冷启动时，即使旧连接仍在退出，内置翻译也有独立的可用名额。

### 本机与自定义服务的边界

[离线客户端](../crow_overlay_app/translate/offline.py)按需启动 `offline/CrowOffline.exe`，通过标准输入输出的匿名管道逐行收发 UTF-8 JSON，无需监听端口。[模型进程](../crow_overlay_app/translate/offline_worker.py)使用 SentencePiece 和 CTranslate2 在 CPU 上推理。可在用户框选时用固定短词预热英译中。对轻量模型容易重复或补写的常见英文问候语，仅在整句匹配时用本地短语表，长句仍交给模型。自动模式下，本机翻译失败仍可能联网。处理敏感文本时请选择「仅本机翻译」或「仅识别文字」。

[自定义适配器](../crow_overlay_app/translate/custom.py)限制目标地址和响应大小，拒绝自动重定向，禁用从环境继承的代理和凭据。远端要求 HTTPS，仅回环地址允许 HTTP。Ollama 使用固定的本机地址，并核对已安装的模型及云端标识。下载模型可能联网，用户自行部署的服务也可能向外转发文字，需要信任服务本身。

[部署模块](../crow_overlay_app/translate/deployment.py)只接受预设的 TranslateGemma 型号。用户确认后，它向本机 Ollama 发起下载请求并读取分层进度与校验状态。取消操作关闭本次下载连接，不删除模型。

选择记住配置后，[翻译器设置](../crow_overlay_app/translate/saved.py)通过 [Windows 凭据管理器](../crow_overlay_app/platform/vault.py)保存，与代码解读的服务密钥分开。记录中的 SHA-256 用于发现意外损坏，凭据保护由 Windows 提供。

### 缓存、历史和失效条件

| 数据 | 复用条件 | 上限或失效条件 |
| --- | --- | --- |
| OCR 行框 | 图像尺寸、模式和像素的 BLAKE2b 摘要相同 | 仅上一次成功识别的图像 |
| 已接受的译文 | 文字、源语言、目标语言、引擎和本机优先策略一致 | 内存中最多 128 项，单项原文不超过 3000 字符 |
| 内置在线片段 | 服务、地址、片段和语言方向一致 | LRU 最多 256 项 |
| 最近翻译 | 原文和译文成对去重 | 当前翻译进程最多 20 对 |
| 代码解读 | 代码、服务配置、思考强度和模型一致 | 当前解读进程最多 12 项，清空或切换配置时清理 |

自定义翻译绕过内置词条和译文缓存，避免更换服务后显示上一服务的译文。关闭选区会结束该次操作，进程内的历史与缓存仍可能保留到退出。

## 代码解读和界面绘制

[原位解读设置](../crow_overlay_app/code_reader/profiles.py)与服务地址、模型绑定。开启后，`Alt+C` 松手即可将识别出的代码文字交给当前解读服务。翻译引擎的离线设置只控制翻译。行尾提示与编辑器注释都按源代码行号定位，原文件保持不变。

[本地规则](../crow_overlay_app/code_reader/quick.py)可以先给出提示。[流式解析](../crow_overlay_app/code_reader/engine.py)对首个摘要和首条注释做有限次数的提前检查，之后将密集到达的片段按约 80 毫秒合并解析。流结束时再按完整结果的校验规则处理，避免最后一条注释因节流遗漏。取消后的预览不再更新当前窗口。

- [ThemeTokens](../crow_overlay_app/ui/theme.py)统一白昼玻璃、暗夜磨砂和暖调纸感的颜色、字号与布局尺寸。切换主题时更新现有控件，保留编辑内容、光标和滚动位置。Windows 11 的圆角、标题栏颜色和背景材料按系统支持情况启用。
- [浮条布局](../crow_overlay_app/ui/tool_layout.py)提供同一套缩放后的按钮矩形给[绘制](../crow_overlay_app/ui/toolbar_art.py)和命中测试。[公共控件](../crow_overlay_app/ui/controls.py)使用 Pillow 4 倍超采样。相同绘制参数跳过按钮重绘，行号槽按可见行及标记变化刷新。
- [行尾提示](../crow_overlay_app/ui/inline.py)用 Pillow 灰度差分、阈值和包围盒查找最左侧遮挡，代替 Python 逐像素循环。仍以灰度差大于 27 为遮挡，预留 5 像素间隙。提示按截图时的位置排列，底层编辑器滚动后需要重新框选。

## 空闲轮询前后对比

基线选用[完成分层后的 `590fa49`](https://github.com/Gary-KU/Inkwing/commit/590fa494cd278231a1f01d0a52340d2e4d7d512f)，便于逐个对照同名控制器。下表是源码中的计划间隔，单位为毫秒。Tk 调度、系统负载和用户输入都会影响实际执行时间。

| 任务 | 基线空闲 | v1.2.0 空闲 | 活动时的变化 |
| --- | --- | --- | --- |
| 解读窗口 `poll` | Alt+C 开启 15，关闭 180 | 均为 80 | 有任务、选区或框选请求时保持 15 |
| 解读热键状态 `sync_key` | 每次轮询检查 | 稳定时至少间隔 300 | 原先每 15 检查，现按同样规则节流。主动切换、激活或活动状态变化立即检查 |
| 翻译热键 `poll_keys` | 10 | 32 | 有请求或非空闲时保持 10，仅状态改变时调用 `set_active` |
| 翻译结果 `poll` | 60 | 停止续排 | 框选、运行或持有选区时保持 25 |
| 浮条指针 `interaction` | 非运行时 140 | 停止续排 | 运行时原为 45，现仅浮条已映射或拖拽时维持 45 |

解读窗口在 Alt+C 开启时，计划轮询从每秒约 67 次降至约 12.5 次。关闭 Alt+C 时，80 毫秒反而比原来的 180 毫秒更频繁，目的是让其他进程唤起窗口时仍能及时响应。沉浸模式下完全透明但仍映射的浮条也需跟踪指针，才能在靠近时出现。以上数字不能直接换算成整机 CPU 降幅。

## 离线基准

以下数据来自 v1.2.0。在一台 Intel Core i5-14400、Python 3.12.10 x64、Pillow 12.3.0 的 Windows 电脑上，使用中英双向 CPU 离线包运行[合成图片基准](../tests/bench_translation.py)。下表每格为 **P50 / P95，单位毫秒**。

| 输入 | 新图到 OCR 预览 | 新图到原位图层完成 | 同图立即重选到图层完成 |
| --- | ---: | ---: | ---: |
| 英文界面词条 | 17.8 / 20.0 | 18.6 / 21.2 | 0.9 / 1.1 |
| 英文单句 | 38.4 / 39.7 | 96.1 / 108.6 | 2.1 / 3.2 |
| 英文四行段落 | 117.7 / 120.8 | 290.9 / 313.7 | 3.6 / 4.1 |
| 中文单句 | 64.8 / 72.5 | 128.9 / 146.0 | 3.5 / 4.2 |

**如何解读。** 三列均从提交任务前开始计时，包含图像复制、队列等待及线程调度。第一列到收到预览为止，后两列到收到带有效原位图层的结果为止，已包含识别阶段。计时不含生成样图、桌面截图、Tk 显示或屏幕刷新。首次英文样本用时 520.2 毫秒，随后首次中文样本用时 306.0 毫秒。两次各测一次用于预热，未计入分位数，也不代表程序完整启动耗时。

**如何取样。** 每组 20 张白底黑字样图，英文使用 22 像素 Arial，中文使用 22 像素微软雅黑。词条各不相同，句子和段落使用变化的编号。每张图随即重复一次，共计 160 次正式提交。脚本核对识别文字与模型调用次数，词条走本地词表，其他新图各调用一次离线模型，立即重选均不再调用。分位数取排序后的第 10 和第 19 项。小样本数据反映该机器预热后的处理耗时，无法评估真实截图的识别准确率、翻译质量、联网耗时或跨版本加速比例。

### 在 Windows 上复现

在项目根目录准备 Python 3.12 x64、项目依赖、OCR 运行库和可信的双向离线包。默认安装位置可直接运行以下命令。基准使用「仅本机翻译」，拦截并检查 `requests` 的 HTTP 发送，不读取真实桌面。

```powershell
py -3.12 -B -m tests.bench_translation --samples 20
```

离线包位于项目根目录的 `offline` 子目录时，可指定包含 `CrowOffline.exe` 的目录。单元测试与离线冒烟测试可分别运行。

```powershell
py -3.12 -B -m tests.bench_translation --pack .\offline --samples 20
py -3.12 -B -m unittest discover -s tests
py -3.12 -B -m tests.smoke --verify --offline
```

安装了双向离线包的用户也可以从安装目录执行 `.\CrowOverlay.exe --verify --offline --local-pack` 检查实际打包程序和两个翻译方向。

## 关键行为的回归测试

| 修改范围 | 优先查看的用例 |
| --- | --- |
| 快捷键与选区 | [延迟消息、时钟回绕与框选权交接](../tests/test_capture.py) · [空闲定时器与隐藏浮条](../tests/test_overlay_performance.py) |
| 识别与重译 | [取消识别后停止提交文字](../tests/test_workers.py) · [切换服务时避免发送过期画面](../tests/test_translator_switch.py) |
| 在线备用 | [并行需要用户开启、首个有效结果与 MyMemory 等待顺序](../tests/test_translation_speed.py) |
| 解读与绘制 | [单字符流、末尾校验、取消与重复绘制](../tests/test_render_stream_perf.py) |
