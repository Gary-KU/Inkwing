# 墨翎 · Inkwing 架构与性能

[中文使用说明](../README.zh-CN.md) · [English](../README.md) · [更新日志](../CHANGELOG.md) · [翻译器配置](translators.md) · [离线基准](#离线基准)

本文按当前分支的源码说明翻译、代码解读和桌面伙伴如何共享服务、交接框选权并隔离用户设置。入口规模、轮询对比和离线耗时保留 v1.2.0 的历史记录，便于复测。

| 操作 | 决定结果的机制 |
| --- | --- |
| 连按 `Alt+C`、`Alt+X` | 按 Windows 记录的输入时间判断哪次操作更新。旧界面释放桌面后，新界面才开始接收拖选。 |
| 重选刚看过的文字 | 相同像素可以复用上一次识别。相同文字能否复用译文，还要看语言、引擎、术语占位符和请求策略。 |
| 选择「仅本机翻译」或「自定义翻译器」 | 这两条路径各自独立。服务不可用时显示错误，均不会把待译文字交给内置在线备用服务。 |

## 当前源码的职责边界

| 开发时要改什么 | 应该看哪里 | 需要保持的约定 |
| --- | --- | --- |
| 入口与进程唤醒 | [bootstrap.py](../inkwing/bootstrap.py) 分派当前进程，[overlay/runtime.py](../inkwing/ui/overlay/runtime.py) 管理翻译进程的启动与退出，[launcher.py](../inkwing/platform/launcher.py) 唤醒或启动另一端 | 两个源码入口和打包程序共用同一分派逻辑。显示窗口与发起框选分开处理 |
| 进程内共享服务 | [host.py](../inkwing/ui/host.py) 的 `AppHost` 与 [appearance.py](../inkwing/ui/core/appearance.py) 的 `ThemeWatch` | 每个主程序进程一个宿主。多个偏好订阅共享一次注册表通知，按值变化回调 |
| 翻译界面和任务进度 | [overlay/controller.py](../inkwing/ui/overlay/controller.py) 组合视图，[overlay/flow.py](../inkwing/ui/overlay/flow.py) 调度扫描与结果轮询 | 视图共用一个翻译会话，工作线程只传递数据和图像 |
| 解读界面和操作 | [reader/window.py](../inkwing/ui/reader/window.py) 装配控件，[reader/actions.py](../inkwing/ui/reader/actions.py) 绑定菜单与操作 | 控制器统一调度轮询，动作对象复用最近一次快捷键状态 |
| 分步欢迎页 | [dialogs/welcome.py](../inkwing/ui/dialogs/welcome.py) 管理选择草稿，[welcome_view.py](../inkwing/ui/dialogs/welcome_view.py) 管理控件，[welcome_motion.py](../inkwing/ui/dialogs/welcome_motion.py) 管理动画 | 预览只改草稿，确认后才写入偏好 |
| 桌面伙伴 | [manager.py](../inkwing/ui/companion/manager.py) 管理所有权，[orb.py](../inkwing/ui/companion/orb.py) 处理交互，[orb_store.py](../inkwing/ui/companion/orb_store.py) 负责存取 | 同一 Windows 会话中，翻译和解读只显示一个悬浮球。独立预览的角色和位置单独保存 |
| 菜单、更新与反馈 | [menu.py](../inkwing/ui/core/menu.py)、[menu_art.py](../inkwing/ui/core/menu_art.py) 与 [updater.py](../inkwing/ui/dialogs/updater.py) | 显式指定图标与文本语义。主窗口和悬浮球共用更新服务，打开菜单不触发联网 |
| 滚轮和选区手势 | [wheel.py](../inkwing/platform/wheel.py) 的 `WheelLock`、`SelectionDismiss` 和 `InlineClick` | Windows 钩子线程仅处理输入和投递事件，Tk 主线程核对事件归属并操作窗口 |
| 浮条淡入淡出和自动隐藏 | [immersive.py](../inkwing/ui/core/immersive.py) 的 `Fade`、`AutoHide` 和 `near` | 调度和取消动画都在 Tk 线程上进行。选区外的磨砂由 [inline.py](../inkwing/ui/reader/inline.py) 的 `Focus` 绘制 |
| 选区、面板和按钮 | [geometry.py](../inkwing/ui/core/geometry.py) 计算避让选区的布局，[placement.py](../inkwing/ui/overlay/placement.py) 处理多屏放置，[tool_layout.py](../inkwing/ui/core/tool_layout.py) 计算按钮矩形 | 绘制和点击使用相同的缩放边界 |
| 设置窗口 | [ReaderSettings](../inkwing/ui/reader/settings.py) 与 [TranslatorSettings](../inkwing/ui/dialogs/translator.py) 共用 [InsetForm](../inkwing/ui/core/forms.py) | 复用表单行、密钥遮挡和截图保护。两类服务的地址、授权和凭据各自管理 |
| 原位提示浮条 | [hud.py](../inkwing/ui/reader/hud.py) 的 `InlineHUD` 呈现状态，[profiles.py](../inkwing/code_reader/profiles.py) 管理 `hud_id`、`hud_enabled`、`set_hud` | 原位授权对应确认过的服务和模型 |
| 翻译显示模式与截图偏好 | [config/view_modes.py](../inkwing/config/view_modes.py) 统一定义原位、双语、卡片三种模式并读写偏好 | 沿用 `DisplayMode` 和 `IncludeTranslationInCapture` 注册表值，绘制模块不写入配置 |
| 术语扩展 | [词库设置](../inkwing/ui/dialogs/glossary.py)与[卡片](../inkwing/ui/overlay/card.py)收集选择，[glossary.py](../inkwing/translate/glossary.py)校验并保存，[terms.py](../inkwing/translate/terms.py)匹配与还原 | 词库是本地纯文本数据。交给翻译器的请求不包含整份词库 |
| 中英文混排 | [wrapping.py](../inkwing/ui/overlay/wrapping.py)为[原位](../inkwing/ui/overlay/projection.py)与[双语](../inkwing/ui/overlay/material.py)计算断行 | 按截图像素测量，只在本次字号试排中复用断点。分页仍由原位图层管理 |
| 引擎路由 | [engine.py](../inkwing/translate/engine.py) 的 `OCR_ONLY` 与 `OFFLINE_PACK` | 前者只提取文字，后者在本机翻译。持久化值仍为「仅识别文字」和「仅本机翻译」 |
| 语言与显示偏好 | [language.py](../inkwing/config/language.py) 与 [preferences.py](../inkwing/ui/core/preferences.py) | 支持跟随系统和五种界面语言。`--lang=` 接受 `zh`、`zh-Hant`、`en`、`ja`、`ko`，只覆盖当前进程 |

两个程序沿用 `HKCU\Software\CrowOverlay` 的偏好、Windows 凭据目标前缀和既有启动路径。显示名称和界面语言不影响持久化值、角色 ID 或进程间事件名。

## 从 v1.1.7 到 v1.2.0 的五阶段重构

| 可直接核对的项目 | v1.1.7 | v1.2.0 |
| --- | ---: | ---: |
| [翻译启动文件](https://github.com/Gary-KU/Inkwing/blob/v1.1.7/crow_overlay.pyw) | 1,350 行 | [17 行](https://github.com/Gary-KU/Inkwing/blob/v1.2.0/crow_overlay.pyw) |
| [解读启动文件](https://github.com/Gary-KU/Inkwing/blob/v1.1.7/crow_code.pyw) | 1,132 行 | [6 行](https://github.com/Gary-KU/Inkwing/blob/v1.2.0/crow_code.pyw) |
| 单元测试文件 | 5 | 37 |
| 以 `test_` 开头的测试函数和方法 | 48 | 247 |

行数包含空行与注释。在 v1.2.0 中，两个启动文件只负责选择入口，原先的功能迁到当时的六个包中。测试数量按两个版本中 `test_*.py` 的定义统计。v1.2.0 在 Windows 上实际运行了全部 247 项。另外还有启动真实窗口的冒烟验证和独立的离线基准。测试数无法代替分支覆盖率。

### 五次可以独立审阅的重构

| 提交 | 目标 | 对维护者的影响 |
| --- | --- | --- |
| [阶段 1 · `ca89cc3`](https://github.com/Gary-KU/Inkwing/commit/ca89cc3c950722e18511560081828f50f522c76c) | 保留两个启动入口 | 把实现迁入应用包，解读模块可单独导入，导入不会启动 Tk 主循环。 |
| [阶段 2 · `a051cf0`](https://github.com/Gary-KU/Inkwing/commit/a051cf015deb2ca6c142eeb06412e0b15511ee2f) | 收拢平台依赖 | Win32、Tesseract、注册表和模型预设集中维护。Windows 句柄、数据类型和资源释放方式无需各窗口分别定义。 |
| [阶段 3 · `0ff9f42`](https://github.com/Gary-KU/Inkwing/commit/0ff9f420c6ad2876c18709063d6befc2b53012d9) | 拆开状态和后台任务 | 窗口负责交互，会话记录当前选区，工作线程处理带取消令牌的任务。离线冒烟验证有了单独入口。 |
| [阶段 4 · `9c578e9`](https://github.com/Gary-KU/Inkwing/commit/9c578e9d9d64c58268a8c358a940635b374b59cf) | 统一绘制和交互 | 尺寸和配色来自同一套主题参数。高 DPI 缩放后的按钮边界同时用于绘制和命中测试，切换主题无需重建整个编辑区。 |
| [阶段 5 · `590fa49`](https://github.com/Gary-KU/Inkwing/commit/590fa494cd278231a1f01d0a52340d2e4d7d512f) | 把接口变成可检查的约定 | 为关键接口补充类型和说明，统一格式，在打包后的程序上重跑离线验证。 |

例如，新增一个兼容翻译服务时，协议和响应校验集中在 [custom.py](../inkwing/translate/custom.py)，界面只传递不可变的服务配置。请求失败、取消和切换服务可在本机用[回环 HTTP 测试](../tests/test_translator_http.py)与[会话切换测试](../tests/test_translator_switch.py)检查，无需改动全局热键、OCR 或桌面图层。

## 模块与运行边界

[翻译入口](../crow_overlay.pyw)和[解读入口](../crow_code.pyw)只在直接运行时调用 [`bootstrap.launch()`](../inkwing/bootstrap.py)。启动时先由 [`before_launch()`](../inkwing/ui/dialogs/welcome.py) 判断是否显示欢迎页，取消则退出。随后初始化语言并按需导入目标模块。解读入口或 `--code` 进入解读窗口，翻译入口的 `--verify` 或 `--test` 进入冒烟验证，其余情况进入翻译主循环。

| 包 | 负责的工作 | 关键入口 |
| --- | --- | --- |
| `config` | 读写当前用户的偏好，解析服务配置，定义语言和角色元数据 | [settings.py](../inkwing/config/settings.py)、[characters.py](../inkwing/config/characters.py) |
| `platform` | 延迟绑定 Win32 API，管理热键、命名事件、启动、窗口、输入与凭据 | [win32.py](../inkwing/platform/win32.py)、[shortcut.py](../inkwing/platform/shortcut.py)、[launcher.py](../inkwing/platform/launcher.py) |
| `ocr` | 在本机调用 Tesseract。翻译保留行框，代码识别保留缩进和行序 | [translation.py](../inkwing/ocr/translation.py)、[code.py](../inkwing/ocr/code.py) |
| `translate` | 管理会话、任务取消、段落合并、服务选择和模型进程 | [session.py](../inkwing/translate/session.py)、[workers.py](../inkwing/translate/workers.py) |
| `code_reader` | 管理解读任务、本地提示、流式结果和行号映射 | [controller.py](../inkwing/code_reader/controller.py)、[annotations.py](../inkwing/code_reader/annotations.py) |
| `updates` | 整理发布信息，协调每日检查，执行可取消的检查、下载和校验。工作线程不持有 Tk 对象 | [release.py](../inkwing/updates/release.py)、[jobs.py](../inkwing/updates/jobs.py) |
| `ui` | 由 [host.py](../inkwing/ui/host.py) 管理进程内共享服务，各子包负责特定界面 | [core](../inkwing/ui/core) 共享控件与绘制、[overlay](../inkwing/ui/overlay) 翻译、[reader](../inkwing/ui/reader) 解读、[dialogs](../inkwing/ui/dialogs) 对话框、[companion](../inkwing/ui/companion) 桌面伙伴 |

翻译与代码解读可分别运行在两个进程中，各有自己的 Tk 主线程。热键监听线程传递按键和请求编号，后台任务传递数据或 Pillow 图像。**更新控件、创建 `ImageTk.PhotoImage` 和操作窗口都由创建窗口的 Tk 主线程完成。** 跨进程协调使用 Windows 会话内的命名对象。

### 启动、唤醒与框选

[`platform.launcher`](../inkwing/platform/launcher.py) 先向已有进程发送命名事件，无法唤醒时才创建进程。源码模式从 [paths.py](../inkwing/paths.py) 取得脚本绝对路径，优先使用同目录的 `pythonw.exe`，缺失时使用当前解释器。打包模式直接复用当前可执行文件，解读端追加 `--code`。两种方式都无需查询安装器 GUID，也不依赖默认安装路径。

| Windows 会话内的命名事件 | 用途 |
| --- | --- |
| [`Local\CrowOverlayAppShow`](../inkwing/platform/hotkeys.py) | `show_app()` 唤醒翻译工具条 |
| [`Local\CrowCodeReaderShow`](../inkwing/platform/shortcut.py) | `show_app(code=True)` 唤醒解读窗口，保留正在查看的内容 |
| [`Local\CrowCodeReaderCapture`](../inkwing/platform/shortcut.py) | `capture_code(ticket)` 通知解读端接手本次框选 |
| [`Local\InkwingWelcome`](../inkwing/ui/dialogs/welcome.py) | 首次启动期间再次打开应用，唤起已有的欢迎页 |
| [`Local\InkwingDesktopCompanion`](../inkwing/ui/companion/manager.py) | 持有者显示悬浮球，另一端可通知它刷新角色 |
| [`Local\InkwingMascotPreview`](../inkwing/ui/companion/preview.py) | 独立预览重复启动时通知已有预览实例 |
| [`Local\InkwingDailyCheck`](../inkwing/updates/jobs.py) | 短暂保护每日检查时间的读取和写入，避免两个进程重复预约 |

命名事件只负责通知。已有解读进程从 `CaptureSwitch` 的共享映射 `Local\CrowCaptureSwitch2` 读取请求，冷启动则携带 `--capture --ticket=…`。[`open_code()`](../inkwing/ui/overlay/controller.py) 在结束当前翻译前核对请求，启动器沿用原编号，避免旧请求抢走新选区。

[翻译选区](../inkwing/ui/overlay/selection.py)和[解读选区](../inkwing/ui/reader/selection.py)通过 `win32.activate_picker()` 给框选窗口的 HWND 设置 `Inkwing.SelectionPicker` 属性，结束时调用 `clear_picker()`。[orb_host.py](../inkwing/platform/orb_host.py) 通过 `win32.is_picker()` 识别前台框选窗口，普通半透明 Tk 窗口不会被误判。系统 `Win+Shift+S` 仍按 Windows 截图进程识别。框选的置顶守卫会让出系统截图窗口，Alt+C 的输入层、遮罩和可穿透提示层在内部 OCR 前一并移除。

普通菜单、解读主窗、设置和反馈允许外部截图。InsetForm 在 Windows 确认排除窗口后才显示密钥，恢复遮挡并刷新桌面合成后才重新开放截图。实时翻译在每次取图前后检查标有 Inkwing.ApplicationPanel 的可见窗口，若遮住选区就跳过该帧，650 毫秒后重试。手动翻译和待机不执行这项检查。

### 进程内的服务生命周期

翻译和解读分别显式创建一个 [`AppHost`](../inkwing/ui/host.py)。宿主接收调用方的 Tk 根窗口，负责进程内的更新、伙伴、偏好订阅以及可重复唤起的反馈和欢迎窗口。调用方保留 Tcl 解释器的所有权。

1. `observe(theme, apply)` 建立一个 [`ThemeWatch`](../inkwing/ui/core/appearance.py)。外观、每日检查开关和后续接入的角色各自调用 `subscribe(read, changed, initial)`，保存各自的前值。只有值发生变化时才调用 `changed(value)`，订阅者可以独立退订。
2. `start()` 启动更新调度并接入桌面伙伴。只为框选而启动的解读进程传入 `defer_companion=True`，等主窗口首次显示才调用 `attach_companion()`。
3. `close()` 可重复调用。它先停止偏好通知，再释放伙伴、更新任务、欢迎页和反馈窗口，最后由调用方销毁 Tk 根窗口。

`ThemeWatch` 共用一次异步 `RegNotifyChangeKeyValue` 注册。正常情况下 Tk 每 240 毫秒检查事件，收到通知后重新注册并采样。注册表键尚未创建或通知不可用时，每 2.5 秒重试。本地保存后可直接 `refresh()`，稍后到达的同值通知不会重复触发回调。

### 欢迎页的草稿与动画

[`Welcome`](../inkwing/ui/dialogs/welcome.py) 载入一份 `Choices` 快照，按语言、外观、桌面伙伴、每日更新检查和登录启动五步编辑草稿。首次运行和从菜单重新打开共用该流程。返回上一页会保留选择，取消会丢弃草稿。重新打开后确认时，只提交与打开时不同的选项，避免覆盖另一进程刚保存的偏好。

[`WelcomeView`](../inkwing/ui/dialogs/welcome_view.py) 保留各页控件，通过 `WelcomeActions` 回调传递操作。[`WelcomeMotion`](../inkwing/ui/dialogs/welcome_motion.py) 用同一个 [`Motion`](../inkwing/ui/core/motion.py) 调度翻页、问候和开关动画。快速反向翻页时从当前姿态继续，关闭窗口前停止动画。

### 桌面伙伴与独立预览

[characters.py](../inkwing/config/characters.py) 集中定义 `off`、`crow`、`naiwa`。`CHARACTERS` 保存两个可见角色的未翻译名称、强调色、动画与声音参数、贴图及录音标识，供[角色选择器](../inkwing/ui/dialogs/companion_picker.py)、[绘制](../inkwing/ui/companion/orb_art.py)和[播放](../inkwing/platform/orb_sound.py)共用。

单击悬浮球控制菜单开关。已展开时第一次点击只收起菜单，第二次按下必须在系统双击时限和缩放后的距离阈值内，松手且未拖动才触发角色反应。打开菜单的延时回调会检查前台窗口，避免焦点切走后弹出。

启用后，只有创建伙伴事件的进程绘制悬浮球，每 240 毫秒检查桌面状态。另一进程立即关闭重复句柄，每 1.5 秒检查一次所有者是否仍在，原进程退出后可接手。关闭伙伴会取消它的定时器、释放窗口与句柄。

[`Orb`](../inkwing/ui/companion/orb.py) 通过 [`CompanionStore`](../inkwing/ui/companion/orb_store.py) 读写偏好。`choose` 负责切换或关闭角色，`save` 负责保存当前交互状态。

| 使用场景 | 存储实现 | 写入边界 |
| --- | --- | --- |
| 主程序内嵌悬浮球 | `RegistryStore` | 位置与声音只写 `DesktopCompanionOptions`。明确选择角色时才写 `DesktopCompanion`，避免拖动结束时覆盖另一个进程刚选的角色 |
| 独立预览 | `PreviewStore` | 使用预览目录的 `preview.json` 保存 `skin`、`x`、`y`、`sound`。角色无效时回退到奶蛙，目录只读时仍可体验当前会话 |

[`ui/companion/preview.py`](../inkwing/ui/companion/preview.py) 的 `run(folder)` 是独立预览入口。它从指定目录加载角色资源和 `preview.json`，在自己的 Tk 主循环中运行。预览复用宿主提供的手动更新和反馈入口，不调用 `host.start()`，不会注册全局热键、启动每日检查或争用主程序的伙伴事件。

### 菜单契约与共享更新

[`Menu`](../inkwing/ui/core/menu.py) 处理页面栈、键盘和点击。[`menu_art`](../inkwing/ui/core/menu_art.py) 在布局时一次性解析文本，以同一份结果测量、绘制并生成命中区域。悬浮球的紧凑菜单复用相同规则。常规菜单按内容确定宽度，长说明在本行下方显示。过长的自定义模型 ID 只在绘制时省略中间部分，回调保留原值。菜单按工作区和 DPI 分页，保留子页返回行，回退时按原菜单项恢复页码与焦点。翻译首层根据待命或已有选区切换，显示行为与偏好分别由延迟构建的子菜单承载。

| 菜单行字段 | 调用约定 |
| --- | --- |
| `label`、`detail` | 默认传入未翻译的消息键（key）。动态内容通过 `label_args`、`detail_args` 传参，例如 `detail="新版 v{0}"` 配 `detail_args=(version,)` |
| `literal`、`detail_literal` | 分别标记需要原样显示的主文案或说明，如模型名、历史文字或版本号。跳过翻译和格式化。子菜单返回行继承父项的 `literal` 与 `label_args` |
| `icon` | 显式指定图标。绘制层不根据显示文案推断图标，主题色样用 `icon="swatch"` |

主窗口的「更新与反馈」和悬浮球的「软件更新」共用 [`support_row(host, compact=…)`](../inkwing/ui/dialogs/updater.py)。悬浮球通过 `host.update_row()` 获取紧凑版本，反馈单独连接 `host.open_feedback()`。两处调用同一进程的 `host.updates`，共享检查任务、窗口和每日开关。

构建菜单只读取本地版本提示。自动检查由 [`jobs.reserve_check()`](../inkwing/updates/jobs.py) 跨进程协调，关闭每日检查或使用仅本机翻译、仅识别文字、自定义翻译器时跳过。缓存版本只用于提示，下载前需重新核实发布信息。下载和启动安装程序分别需要用户确认。

## 从框选到原位译文

[翻译进程入口](../inkwing/ui/overlay/runtime.py) 在创建 Tk 窗口前启用 DPI 感知并取得单实例信号。正常运行时注册热键并启动共享服务。离线冒烟测试使用独立的 `CaptureSwitch` 名称，沿用同一套窗口、任务队列与 Tk 事件循环，不抢占用户正在使用的全局热键。退出时释放服务、选区、语音和热键，停止任务，取消定时器，最后销毁 Tk 根窗口。

[`OverlayController`](../inkwing/ui/overlay/controller.py) 在 Tk 主线程显式组合四个视图，协调热键、框选权和焦点。每个视图持有自己的控件，通过各自的 `Protocol` 回调请求跨窗口操作。[架构测试](../tests/test_ui_boundaries.py) 检查运行时导入环、共享控件依赖方向和四个视图之间的隔离。它们共享同一个 [`TranslationSession`](../inkwing/translate/session.py)，切换原位、双语和卡片时沿用同一选区及结果。

| 视图 | 回调协议 | 负责的工作 |
| --- | --- | --- |
| [`SelectionPicker`](../inkwing/ui/overlay/selection.py) | `PickerActions` | 管理全桌面画布、指针捕获和拖选矩形，松手时核对框选权 |
| [`OverlaySurface`](../inkwing/ui/overlay/surface.py) | `SurfaceActions` | 管理译文图层、聚焦遮罩、选区边框、截图偏好、滚动模式与原文窗口跟踪 |
| [`ToolbarView`](../inkwing/ui/overlay/toolbar.py) | `ToolbarActions` | 使用只读的 `ToolbarState` 绘制浮条，按实际显示的按钮矩形处理点击和提示 |
| [`ResultCardView`](../inkwing/ui/overlay/card.py) | `CardActions` | 管理卡片正文、复制和朗读，按需打开[本次翻译历史](../inkwing/ui/overlay/history.py) |

[`OverlayMenus`](../inkwing/ui/overlay/actions.py) 打开子菜单时读取当前状态，通过 `MenuActions` 把命令交给控制器。绘制和键盘导航由 `ui/core` 处理。自定义翻译器窗口只收到当前设置及保存、关闭回调，试译不切换引擎。[`OverlayPolicy`](../inkwing/ui/overlay/policy.py) 控制偏好写入、焦点、点击结束和滚轮拦截，供冒烟验证复用同一套视图。

[`TranslationFlow`](../inkwing/ui/overlay/flow.py) 在 Tk 线程扫描画面、向 [`WorkerPool`](../inkwing/translate/workers.py) 提交任务、轮询结果和安排重试。`invalidate()` 清除重试时间，递增当前会话的 `epoch` 并取消旧任务。已经入队的结果仍须通过 `session.accepts(task_id)` 和框选权检查。仅在框选、翻译或仍有选区时安排一个 25 毫秒的结果定时器，回到空闲后停止续排。

[`PanelLayout`](../inkwing/ui/overlay/panels.py) 根据当前视图安排框选提示、浮条、译文图层和结果卡片的位置。它负责切换译文、原文暂览与分页，使用实际的浮条尺寸计算停靠位置，并在放置浮条和卡片时应用截图偏好。[`PanelDrag`](../inkwing/ui/overlay/drag.py) 让浮条和卡片一起移动，固定位置保存在当前会话中。[placement.py](../inkwing/ui/overlay/placement.py) 按显示器工作区约束坐标，支持主屏左侧或上方的负坐标。未固定时优先选择与原文重叠最少的位置。

[projection.py](../inkwing/ui/overlay/projection.py) 负责原位像素修补、文字回排和分页。[material.py](../inkwing/ui/overlay/material.py) 负责文字测量、颜色采样、双语面板和进度提示。带原始 OCR 行框的任务只预先生成原位图层，双语面板由 `OverlaySurface` 按需绘制。缺少原始行框时，`render()` 可调用 `material` 尝试行间排版或独立译文条。两者都使用 Pillow 生成图像，Tk 主线程负责显示。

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

1. **框选与截图。** 翻译会话依次进入 `waiting`、`pick`、`run`。框选提示条先合成静态图再显示，允许鼠标穿透到选区画布。其他可交互窗口遮挡时，先置顶提示条，再将画布放到它正下方，避免半透明遮罩短暂盖住提示条。即使用户开启「截图时保留翻译」，[内部取图](../inkwing/ui/overlay/surface.py)也会临时将相交的浮层排除在采集之外，取图后恢复，避免实时翻译反复读到自己的译文。
2. **识别与取消。** [翻译 OCR](../inkwing/ocr/translation.py)在英文句首或分句边界结合后续动词判断代词 `I` 是否被误读为竖线，避开常见的字段分隔和管道写法。代码解读使用独立的识别路径。提交时复制选区图像，按任务保存方向、引擎和适用的自定义配置。一个 OCR 线程和两个翻译工作线程在无任务时等待条件变量。识别和翻译各自只保留最新的待处理任务。新任务取消旧令牌，旧请求即使稍后返回，也要经过发布检查和 Tk 侧的会话检查。已经发出的 HTTP 请求无法撤回。
3. **段落与回排。** [段落模块](../inkwing/translate/paragraph.py)参考行间距、缩进、栏位和标点合并连续正文，减少逐行请求。译文行数变化时按块回排。[原位绘制](../inkwing/ui/overlay/projection.py)参考文字周围的背景、字号和对比度，尽量保留原有分隔符。原位和双语优先保留英文专名、分数、小数、版本号、百分比和常用计量单位，尽量让标点和正文同行。窄选区优先在词间换行，实在放不下再拆词。原位绘制时，溢出行框的字形在行内缩放。长文可在选区内翻页，或打开卡片阅读全文。照片、纹理和复杂多栏页面可能出现修补痕迹或错行。
4. **实时更新。** 持续框选期间比较最大为 640 × 400 的灰度缩略图。最大像素差小于 22 时视为未变化，通常隔 650 毫秒再检查。等待服务恢复时，同一画面隔 1.5 秒检查重试时间。出现新画面就清除上一帧的识别快照，避免切换引擎时误发旧文字。很细微的变化可能被缩略图过滤。

### 滚动、右键与切换窗口

[`WheelLock.select()`](../inkwing/platform/wheel.py) 在框选层撤下后，以选区中心下方的根窗口为原文窗口。滚轮按指针所在的根窗口判断，作用范围包含选框外的同一窗口。仅处理标准纵向与横向滚轮消息 `WM_MOUSEWHEEL` 和 `WM_MOUSEHWHEEL`。键盘、滚动条和部分触控板手势可能绕过这条路径。

| 「框选后滚动」 | `TranslationScrollMode` | 原文窗口收到滚轮输入时 |
| --- | --- | --- |
| 结束翻译并滚动 | `dismiss` | 投递一次结束请求，放行原始消息，首个滚轮动作也能滚动页面 |
| 锁定滚动 | `lock` | 拦截滚轮消息，保留当前翻译 |
| 允许滚动 | `allow` | 放行滚轮消息，保留当前翻译 |

[`settings.scroll_mode()`](../inkwing/config/settings.py) 优先读取有效的 `REG_SZ` 模式。缺失或无效时，旧 `LockTranslationScroll` 的显式 `DWORD` 值 `1` 对应锁定、`0` 对应允许，其余情况默认 `dismiss`。读取时不改写配置，用户选择新模式时只保存新键。

右键在原文窗口的选区内按下并松开才触发结束。滚动和右键共用 `SelectionDismiss`，Tk 主线程核对对象身份，重选或改模式前排队的旧事件会失效。右键点击浮条打开菜单。按 `Esc` 时依次优先关闭翻译器设置、返回上一级菜单、取消框选或结束翻译。双击原位译文仍可结束，双击卡片正文仍为复制。

[`SelectionFocus`](../inkwing/platform/orb_host.py) 在框选前记住前台窗口，避免跨屏选取非活动窗口后，焦点还原被误判为切窗。进入 `run` 后，控制器在处理输入、取图前后和接收结果时核对前台窗口。切换到其他应用窗口会结束本次翻译，实时、固定位置和相机开关都不阻止结束。翻译进程自身的面板和识别出的系统截图窗口不会触发切窗结束。

## Alt+C 与 Alt+X 如何交接选区

[CaptureSwitch](../inkwing/platform/shortcut.py)分别处理两件事。**请求编号决定谁应当显示，桌面互斥量决定谁现在可以显示。** 以下展示 `Alt+C` 已进入框选，随后按下 `Alt+X` 的情况。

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
- 双击手势独立核对当前选区、目标窗口和系统双击阈值。旧手势不能结束新会话。

## 翻译请求会去哪里

[引擎选择](../inkwing/translate/engine.py)与[请求调度](../inkwing/translate/transport.py)分开。OCR 在电脑上完成。翻译服务接收待译文字和必要的请求参数，截图留在本机。

| 模式 | 请求路径与失败处理 |
| --- | --- |
| 仅识别文字 | OCR 线程直接返回原文，不等待模型或网络。 |
| 仅本机翻译 | 先匹配本地词条，再尝试中英双向离线包。包缺失、模型异常或语言不支持时提示原因。 |
| 自动切换 | 先查本地词条。开启「本机优先」后可尝试离线包。需要联网时按可用性选择 Google、Mozhi · Google 和 MyMemory。两个旧自动模式均读取为「自动切换」。 |
| 固定在线引擎 | 只使用所选服务。Google 有两个请求入口，Mozhi 使用 Google 翻译后端。 |
| 自定义翻译器 | 仅访问用户指定的 Ollama、OpenAI 兼容服务或 LibreTranslate。配置缺失时提示配置，不加入自动切换。 |

### 术语匹配与隐私

1. [内置 JSON](../packaging/glossaries/README.md)包含 7 套英译简中词库，默认开启「品牌与地名」「商务英语」。用户可在「偏好设置 → 术语扩展」切换领域、导入词库或编辑个人词条。在卡片中按住 Shift 拖选，再右键点击所选文字，也能预填原词或译法。
2. [存储模块](../inkwing/translate/glossary.py)校验词库版本、字段、条数和长度，保存前先写同目录临时文件再替换。启用状态、导入内容和个人词条保存在 `%LOCALAPPDATA%\Inkwing\glossary.json`，采用明文 JSON。导出个人词典时不保留领域限制，请先移除敏感信息。
3. [匹配模块](../inkwing/translate/terms.py)按翻译方向匹配字面词条，同一起点先试较长的短语。同一原词优先使用已启用领域的个人设置，其次是通用个人设置，最后是词库。目标值为 JSON `null` 时保留原文。仅识别文字时不做术语替换。
4. 全部命中时可直接返回本地结果。部分命中时，只把带编号占位符的上下文交给当前翻译器。返回后核对编号，允许调序，拒绝缺失、重复或凭空增加的编号，再在本机还原。整份词库不随请求发送，未匹配的文字仍可能发往在线服务。

### 自动切换、超时和限流

- 安装中英离线包且选择「自动切换」时，「偏好设置」提供「技术长文优先在线」，默认关闭。开启后，[技术文本判断](../inkwing/translate/quality.py)依据英文长度、词数和不同技术关键词决定是否优先在线英译中。命中时优先于「本机优先」，在线失败再尝试本机离线包。短文本和固定引擎的请求顺序不变。切换本身不会重发当前选区，也不保证提高准确度或缩短耗时。

- 调度器跳过冷却中的入口，优先复用近期成功的可用主线路。用户开启「慢时并行发送」后，若主线路约 550 毫秒仍未完成，Google 与 Mozhi 可能同时收到相同文字，先返回的有效译文生效。MyMemory 排在最后，前两家失败或处于冷却期且仍有等待时间时才尝试。
- 内置在线服务每批约 **6.5 秒**没有进展就停止等待。成功完成一个非末尾片段可延长等待窗口。长文可能分多个批次，整次翻译耗时可以高于 6.5 秒。
- HTTP 429 或服务明确返回的限流信息显示「服务限流」。确认用量耗尽显示「额度已用完」。两者通常冷却 60 秒，临时连接错误通常冷却 6 秒。失败原因可组合显示，重试参考最早可恢复时间。
- 内置和自定义请求分别使用独立的调度器，每个最多同时执行 4 个服务尝试。这样自定义模型冷启动时，即使旧连接仍在退出，内置翻译也有独立的可用名额。

### 本机与自定义服务的边界

[离线客户端](../inkwing/translate/offline.py)按需启动 `offline/CrowOffline.exe`，通过标准输入输出的匿名管道逐行收发 UTF-8 JSON，无需监听端口。[模型进程](../inkwing/translate/offline_worker.py)使用 SentencePiece 和 CTranslate2 在 CPU 上推理。可在用户框选时用固定短词预热英译中。对轻量模型容易重复或补写的常见英文问候语，仅在整句匹配时用本地短语表，长句仍交给模型。自动模式下，本机翻译失败仍可能联网。处理敏感文本时请选择「仅本机翻译」或「仅识别文字」。

[自定义适配器](../inkwing/translate/custom.py)限制目标地址和响应大小，拒绝自动重定向，禁用从环境继承的代理和凭据。远端要求 HTTPS，仅回环地址允许 HTTP。Ollama 使用固定的本机地址，并核对已安装的模型及云端标识。下载模型可能联网，用户自行部署的服务也可能向外转发文字，需要信任服务本身。

[部署模块](../inkwing/translate/deployment.py)只接受预设的 TranslateGemma 型号。用户确认后，它向本机 Ollama 发起下载请求并读取分层进度与校验状态。取消操作关闭本次下载连接，不删除模型。

选择记住配置后，[翻译器设置](../inkwing/translate/saved.py)通过 [Windows 凭据管理器](../inkwing/platform/vault.py)保存，与代码解读的服务密钥分开。记录中的 SHA-256 用于发现意外损坏，凭据保护由 Windows 提供。

### 缓存、历史和失效条件

| 数据 | 复用条件 | 上限或失效条件 |
| --- | --- | --- |
| OCR 行框 | 图像尺寸、模式和像素的 BLAKE2b 摘要相同 | 仅上一次成功识别的图像 |
| 已接受的译文 | 请求文字、语言方向、引擎、路由策略和占位符模式一致。命中后按当前映射还原术语 | 内存中最多 128 项，单项原文不超过 3000 字符 |
| 内置在线片段 | 服务、地址、片段和语言方向一致 | LRU 最多 256 项 |
| 最近翻译 | 原文和译文成对去重 | 当前翻译进程最多 20 对 |
| 代码解读 | 代码、服务配置、思考强度和模型一致 | 当前解读进程最多 12 项，清空或切换配置时清理 |

自定义翻译绕过内置词条和译文缓存，避免更换服务后显示上一服务的译文。关闭选区会结束该次操作，进程内的历史与缓存仍可能保留到退出。

## 代码解读和界面绘制

[`CodeReaderWindow`](../inkwing/ui/reader/window.py) 管理窗口生命周期、DPI、主题和控件装配。[`ReaderActions`](../inkwing/ui/reader/actions.py) 绑定模型与外观菜单、工具按钮、视图切换和快捷键状态提示。[`CodeReaderController`](../inkwing/code_reader/controller.py) 负责框选权、任务取消与结果投递，按原有轮询节奏通知界面同步快捷键状态。切换主题时直接复用最近的注册状态。

[原位解读设置](../inkwing/code_reader/profiles.py)与服务地址、模型绑定。开启后，`Alt+C` 松手即可将识别出的代码文字交给当前解读服务。翻译引擎的离线设置只控制翻译。行尾提示与编辑器注释都按源代码行号定位，原文件保持不变。

[本地规则](../inkwing/code_reader/quick.py)可以先给出提示。[流式解析](../inkwing/code_reader/engine.py)对首个摘要和首条注释做有限次数的提前检查，之后将密集到达的片段按约 80 毫秒合并解析。流结束时再按完整结果的校验规则处理，避免最后一条注释因节流遗漏。取消后的预览不再更新当前窗口。

- [ThemeTokens](../inkwing/ui/core/theme.py)统一白昼玻璃、暗夜磨砂和暖调纸感的颜色、字号与布局尺寸。切换主题时更新现有控件，保留编辑内容、光标和滚动位置。Windows 11 的圆角、标题栏颜色和背景材料按系统支持情况启用。
- [浮条布局](../inkwing/ui/core/tool_layout.py)提供同一套缩放后的按钮矩形给[绘制](../inkwing/ui/core/toolbar_art.py)和命中测试。[公共控件](../inkwing/ui/core/controls.py)使用 Pillow 4 倍超采样。相同绘制参数跳过按钮重绘，行号槽按可见行及标记变化刷新。
- [行尾提示](../inkwing/ui/reader/inline.py)用 Pillow 灰度差分、阈值和包围盒查找最左侧遮挡，代替 Python 逐像素循环。仍以灰度差大于 27 为遮挡，预留 5 像素间隙。提示按截图时的位置排列，底层编辑器滚动后需要重新框选。自动原位解读尽量共用行尾空白列，在明暗背景上直接显示文字。完整结果复用 AutoHide 与 Fade，浮条淡出后点击穿透，移回代码或注释再显示。显式「贴回行尾」保留选区周边磨砂。

## 空闲轮询前后对比

下表对比[历史基线 `590fa49`](https://github.com/Gary-KU/Inkwing/commit/590fa494cd278231a1f01d0a52340d2e4d7d512f) 与 v1.2.0 的计划间隔，单位为毫秒。Tk 调度、系统负载和用户输入都会影响实际执行时间。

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
| 启动与平台 | [入口分派、源码和打包启动、过期请求、框选标记](../tests/test_launcher.py) · [自启动与已有命令保护](../tests/test_startup.py) · [Win32 句柄与命名事件](../tests/test_win32.py) |
| 共享偏好与界面 | [宿主生命周期与订阅](../tests/test_host.py) · [主题通知](../tests/test_materials.py) · [欢迎页草稿、提交与跨进程变更](../tests/test_welcome.py) · [菜单本地化、图标与高 DPI 命中](../tests/test_menu.py) |
| 桌面伙伴 | [所有权交接与注册表保存](../tests/test_companion.py) · [单击、双击、拖动和预览隔离](../tests/test_orb.py) · [声音资源](../tests/test_orb_sound.py) |
| 更新与反馈 | [每日限次、用户确认与取消](../tests/test_updater.py) · [草稿复用与提交边界](../tests/test_feedback.py) |
| 快捷键与选区 | [延迟消息、时钟回绕与框选权交接](../tests/test_capture.py) · [空闲定时器与隐藏浮条](../tests/test_overlay_performance.py) |
| 滚动与框选交互 | [旧配置与五语菜单](../tests/test_scroll_modes.py) · [滚轮放行、右键与旧手势失效](../tests/test_selection_gestures.py) · [提示条稳定性与置顶顺序](../tests/test_picker_stability.py) |
| 识别与重译 | [取消识别后停止提交文字](../tests/test_workers.py) · [切换服务时避免发送过期画面](../tests/test_translator_switch.py) · [失败状态与实时重试](../tests/test_translation_status.py) |
| 翻译视图 | [浮条绘制和命中](../tests/test_toolbar.py) · [选区与双语面板](../tests/test_focus_material_perf.py) · [原位分页与排版回退](../tests/test_projection.py) · [双击结束当前译文](../tests/test_inline_click.py) |
| 在线备用 | [并行需要用户开启、首个有效结果与 MyMemory 等待顺序](../tests/test_translation_speed.py) |
| 解读与绘制 | [菜单动作、快捷键节流与行号刷新](../tests/test_reader_performance.py) · [单字符流、末尾校验、取消与重复绘制](../tests/test_render_stream_perf.py) |
