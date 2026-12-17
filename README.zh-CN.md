<div align="center">

**简体中文**　/　[English](README.md)

[![墨翎 Inkwing · 点击下载 48 秒中英双语宣传片](docs/media/inkwing.png)](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-1.3.0-48s.mp4)

# 墨翎 · Inkwing

**在原文上看译文，在代码旁读注释。**

Windows 11 x64　·　五种界面语言　·　可选本机翻译

[**下载 v1.3.8**](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.8/Inkwing-Setup-1.3.8-x64.exe)　·　[中英离线包](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-Offline-1.3.0-x64.exe)　·　[校验值](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.8/SHA256SUMS.txt)

[**48 秒中英双语版**](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-1.3.0-48s.mp4)　·　[25 秒纯英文版](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-Kinetic-25s.mp4)

</div>

**墨翎**在当前窗口上方显示临时图层。读 PDF、看终端报错，或在编辑器里读一段陌生代码，都可以直接框选。关闭图层，文档、源码和光标还在原处。

[**MIT 开源**](LICENSE) · [查看源码](crow_overlay_app) · [比较翻译引擎](#翻译引擎)

**翻译方式由你决定。** 既能离线中英互译，也能使用在线服务、接入本机模型或自建 HTTPS 接口。在线服务的可用性因地区和网络而异。

| 想做什么 | 快捷键 | 松开鼠标后 |
| --- | --- | --- |
| 翻译一句话 | <kbd>Alt</kbd> + <kbd>X</kbd> | 显示译文，随时切换原位、双语或卡片 |
| 看不断更新的日志 | <kbd>Alt</kbd> + <kbd>Shift</kbd> + <kbd>X</kbd> | 监测选区，画面变化时更新译文 |
| 读一段代码 | <kbd>Alt</kbd> + <kbd>C</kbd> | 启用快捷键后，先校对再生成，或按授权直接显示行尾提示 |

> [!TIP]
> **试试框选这句**　`Keep this window open during the update.`
> 选「原位」看译文，再点「双语」核对原句。切回「原位」后双击译文框即可结束。也可随时按 <kbd>Esc</kbd> 结束翻译。

## 安装与升级

双击主安装包，在「选择安装位置」页点击「浏览」，选择本机可写的文件夹，例如 `D:\Apps\Inkwing`。首次安装或更换位置时，可新建目录、选择空目录，或选择只存放 `Inkwing-Setup-*-x64.exe` 安装包的目录。升级时默认显示原目录，直接继续即可原地升级。最后一步保留「启动墨翎翻译」的勾选。安装包已含 Python 和简体中文、英文识别组件。首次打开时，向导会带你完成五步设置。

1. **界面语言**　选「系统默认」跟随 Windows 显示语言，或选择简体中文、繁體中文、English、日本語、한국어。代码解读的摘要和注释也会使用所选语言。
2. **选择外观**　点选「白昼玻璃」「暗夜磨砂」或「暖调纸感」，在向导里直接预览。
3. **桌面伙伴**　选择「墨翎小乌鸦」或「奶蛙」，也可保留默认的「不显示」。预览角色时不会播放声音。
4. **自动检查更新**　默认每天检查。是否下载和安装由你决定。
5. **开机自启动**　默认关闭。开启后，每次登录当前 Windows 账户，翻译都会在后台就绪。

可随时返回修改。只有点击「开始使用」才会保存设置。老用户可以从「更新与反馈 → 欢迎与设置…」重新选择。

**悬浮球**　拖动小圆调整位置，单击可见翻译工具栏、代码解读、使用反馈、软件更新和悬浮球设置。菜单展开时，再点小圆就会收起菜单并触发角色反应。菜单收起时也可以直接双击。在「悬浮球设置」中可以切换角色、调整音效或隐藏小圆。截图和共享屏幕时，悬浮球、已展开的菜单和动画均可见。译文截图开关单独控制。

<details>
<summary>查看欢迎界面</summary>

![墨翎欢迎向导的问候语和语言选择](docs/media/welcome.png)

![外观选择与暗夜磨砂预览](docs/media/appearance.png)

![桌面伙伴选择](docs/media/companion.png)

选择「系统默认」时，墨翎会根据 Windows 区域格式，从几十种问候语中选一句向你问好。若无法匹配，就参考系统显示语言。整个过程在本机完成，不查询 IP 地址，也不使用定位服务。

</details>

**只在本机翻译**　退出墨翎，安装中英离线包。安装程序会自动找到主程序所在目录。重新打开「墨翎翻译」，框选前选择「··· → 翻译引擎 → 仅本机翻译」。

**换盘或更换目录**　退出翻译和代码解读，运行主安装包，点击「浏览」，选择新目录并确认迁移。若已通过官方安装包安装 v1.3.0 中英离线包，向导会在本机校验并迁移离线包，无需重新下载。

**如果离线包校验失败**　离线包损坏或无法识别时，向导会停止迁移。仍可选择原目录直接升级。需要换盘时，可先用上方的中英离线包修复，再重新迁移。

**安装与校验**　两个安装包均未签名，可用 PowerShell 的 `Get-FileHash` 对照上方 SHA-256 校验值。墨翎不创建桌面快捷方式。主程序和离线包可从「已安装的应用」分别卸载。

**界面语言**　在翻译浮条「···」或解读窗口的「外观」菜单打开「界面语言」。跟随系统时，若墨翎暂不支持当前显示语言，就会使用英文。修改后，两个程序分别在下次启动时生效。切换界面语言不会改变翻译方向、引擎或 OCR 识别语言。

如果英文版 Windows 上的中文显示为方框，请在系统的「可选功能」里添加简体中文补充字体，然后重启墨翎。

**升级**　v1.3.1 及以上版本可在「更新与反馈 → 检查更新…」中直接升级。v1.3.0 及更早版本请先保存记录，退出翻译和代码解读，再手动安装新版。原地升级沿用原有安装位置、快捷键、主题、引擎偏好及凭据，有旧设置时跳过欢迎页。v1.3.0 中英离线包仍可使用。仓库已迁至 [Gary-KU/Inkwing](https://github.com/Gary-KU/Inkwing)。可执行文件仍为 `CrowOverlay.exe`，旧启动脚本可以继续使用。[查看更新日志](CHANGELOG.md)

## 更新与反馈

打开翻译浮条的「···」或代码解读的「外观」菜单，选择「更新与反馈」。也可以直接点小圆 →「软件更新」，手动检查新版或开关「每天自动检查」。

- **欢迎与设置…**　回到欢迎页，修改界面语言、自动检查更新和登录时启动的设置。在这里切换语言，翻译和代码解读分别在下次启动时生效。
- **检查更新…**　默认每天向 GitHub 查询一次最新正式版。可关闭「每天自动检查」，随时手动查询。选择「仅本机翻译」「仅识别文字」或「自定义翻译器」时暂停自动检查。查询不上传截图、待译文字、代码或凭据。
- **下载与安装**　墨翎只在你点击下载后获取安装包，并核对文件大小和 GitHub 公布的 SHA-256。保存需要的内容并关闭另一个墨翎窗口后，再确认退出当前窗口并打开安装程序。安装前可以取消。
- **使用反馈…**　在墨翎里写好反馈，默认打开邮件草稿，由你确认发送。也可选择 GitHub 公开反馈。点「在 GitHub 预览」时，内容会出现在浏览器地址中并发给 GitHub，提交后公开。请先去掉敏感信息。墨翎不会自动附加截图或日志。

## 看原文，还是看译文

![框住更新提示，在原位译文和双语对照之间切换](docs/media/preview.gif)

- **原位**　参考字形和周围像素修补背景，按原栏宽度重排段落。译文过长时用浮条箭头或键盘左右键翻页。双击译文框结束，固定位置时也有效。
- **双语**　原文保持清晰，译文放在选区旁的深色磨砂面板上。拖动边线或圆点可重选。面板空间不足时，切到卡片阅读全文。
- **卡片**　长译文可滚动，双击正文复制当前显示的文字。浮条或卡片获得焦点后，按住空格可暂看原文。

<details>
<summary>浮条、滚动、截图与提示音</summary>

右键或点击浮条「···」打开菜单。可用上下键选择，按 Enter 确认，左方向键或 Esc 返回。

| 选项 | 用法 |
| --- | --- |
| 原位无感模式 | 默认开启。译文出现后浮条淡出，靠近选区或浮条原位置即可唤回 |
| 固定位置 | 保持浮条可见，点击其他窗口也不会收起结果。拖动小乌鸦、浮条或卡片可整组移动 |
| 框选后锁定滚动 | 默认开启。拦截选区中心所在窗口的鼠标滚轮，不影响其他窗口。键盘、拖动滚动条和部分触控板手势仍可能移动原文 |
| 截图时保留翻译 | 默认关闭。相机图标高亮时，截图、录屏和共享屏幕可能包含译文。开启后单次翻译可用 Esc 或 × 收起。此选项不改变代码解读和设置窗口的截图策略 |
| 外观 | 白昼玻璃、暗夜磨砂、暖调纸感。切换外观保留编辑内容、光标和滚动位置 |
| 完成提示音 | 默认关闭。也可从解读窗口的外观菜单打开。实时翻译只在当前选区第一次成功时响一次，取消与出错时静音 |

</details>

## 翻译引擎

从浮条 **「···」→「翻译引擎」** 选择。单次和实时翻译共用这项设置。已有选区时切换服务会重译当前内容，先确认文字适合交给新服务。

| 选择 | 待译文字会到哪里 |
| --- | --- |
| 自动切换 | 优先尝试近期成功且可用的 Google 或 Mozhi。两者都不可用且本批仍有时间时，再试 MyMemory |
| 固定 Google、Mozhi 或 MyMemory | 只请求所选线路。Mozhi 是第三方转发服务 `mozhi.ducks.party`，上游也使用 Google |
| 仅本机翻译（中英） | 本地词条和可选 OPUS-MT 离线包。语言不支持、模型缺失或推理失败时不会联网回退 |
| 仅识别文字（离线） | 只在本机提取文字，无需翻译模型 |
| 自定义翻译器 | 仅交给你指定的服务。配置缺失、超时或报错时不会转给内置引擎 |

旧版两种自动模式的注册表值都兼容。现在菜单中只有「自动切换」，三家服务都可能收到文字。它有两项可选设置。

- **本机优先**　安装离线包后可开启。优先在本机处理中英文，失败时仍可能联网。
- **慢时并行发送**　默认关闭。开启后，第一条主线路约 550 毫秒没有结果时，Google 与 Mozhi 可能同时收到相同文字，采用先返回的有效译文。MyMemory 仍排在最后。

### 接入翻译器

打开 **「翻译引擎」→「接入翻译器…」**，选好服务后点「试译示例」。试译只提交固定英文 `The file is ready.`，返回译文和请求耗时。确认后点「使用翻译器」。如果按钮显示「使用并重译」，应用时会提交当前选区。

| 服务 | 如何接入 |
| --- | --- |
| Ollama | 启动本机 Ollama，点「获取本机列表」。也可选 TranslateGemma 4B、12B 或 27B，阅读使用条款并确认后按需联网下载。墨翎显示 Ollama 返回的进度与校验状态，收到最终成功状态后才提示完成 |
| OpenAI 兼容 | 填写模型 ID、`/v1` 基地址或完整 Chat Completions 地址，按需填密钥 |
| LibreTranslate | 填写 `/translate` 地址和服务要求的密钥，无需模型名 |

「记住配置」默认关闭。开启并应用后，只在当前用户的 Windows 凭据管理器中保存一套自定义翻译配置，与代码解读密钥分开。改地址会清空密钥输入框。关闭记住并应用可删除已保存的翻译配置。[查看部署示例、接口格式和模型大小](docs/translators.md)

## 读代码

![在查找缓存的函数旁显示临时行尾注释](docs/media/notes.png)

打开「墨翎代码解读」，点左上角模型名 →「模型设置」。内置示例可离线查看，生成新注释需配置解读服务。

**想先校对**　用「框选代码」或「粘贴代码」，检查缩进、标点和敏感内容，再点「生成注释」。每次最多 300 行、12,000 字符。框选时可点「贴回行尾」，粘贴的代码没有屏幕坐标，只在窗口内显示。

**想直接读行尾提示**　在解读窗口启用 <kbd>Alt</kbd> + <kbd>C</kbd> 和「原位提示」。确认当前服务和模型后，用快捷键框选。**松手即把识别出的代码文字发给该服务。** 行尾空间不足时，点选区旁的「展开」。再按快捷键或点 × 可收起。窗口里的「框选代码」仍会先让你校对。

<details>
<summary>解读服务、快捷键与本地提示</summary>

| 服务 | 设置 |
| --- | --- |
| Codex | 使用本机已登录的 Codex CLI。Sol 和 Astra 可选「Fast 加速」，可能消耗更多额度。思考强度和加速选项只影响墨翎的解读请求 |
| DeepSeek、通义千问 | 填写相应服务密钥。通义预设使用阿里云百炼北京地域。可按预设服务地址将密钥保存在 Windows 凭据管理器中 |
| Ollama | 启动本地服务，点「获取模型」选择已安装的模型 |
| 自定义 | 填写 Chat Completions 兼容地址和模型。自定义解读地址及密钥仅本次运行有效 |

「获取模型」只查询列表。快捷键开关变绿表示已注册，遇到占用时会自动重试。框选时按 Esc 或右键可取消。按住空格可查看原码，双击注释正文复制解读。底部滑块调整行尾提示的不透明度。

对常见 Python 表达式、空指针检查和位运算，墨翎可先用本地静态规则给出最多三条提示。此过程不运行源码。模型结果到达后替换提示。行尾图层允许鼠标穿透，代码移位后请重新框选。

</details>

## 数据与限制

- **截图留在电脑上。** Tesseract 在本机识别。内置在线翻译、自定义翻译和解读服务会按各自设置接收文字。实时模式会在画面变化时发起新请求。已发出的内容无法撤回，服务可能继续处理或计费。
- **需要文字留在本机时**，请在框选前选「仅本机翻译」或「仅识别文字」。翻译选项不控制代码解读。自定义翻译远端必须用 HTTPS，仅本机回环地址允许 HTTP，拒绝自动跳转。Ollama 使用 `127.0.0.1:11434`，请自行核实本地服务是否向外转发。
- **会话数据**　最近 20 条翻译和最近 12 项解读缓存分别留在各自进程的内存中，退出相应进程后清空。切换翻译和解读时以最新框选为准，旧结果不会覆盖新选区。
- **识别与网络**　小字号、混排和纹理背景可能导致错字或修补痕迹。请核对代码、单位和数字。限流、额度用尽和超时会分别提示。单次翻译可重试，实时翻译会等待线路恢复。

## 开发与验证

[架构图与历史性能基准](docs/architecture.md)　·　[源码安装与打包](docs/build.md)　·　[发布记录](https://github.com/Gary-KU/Inkwing/releases)

| 模块或目录 | 职责 |
| --- | --- |
| [bootstrap.py](crow_overlay_app/bootstrap.py) | 两个入口共用欢迎页与语言初始化流程，再分派到翻译、解读或冒烟验证 |
| [config](crow_overlay_app/config) | 界面语言、兼容旧键的用户偏好、模型预设和伙伴角色资料 |
| [platform](crow_overlay_app/platform) | Win32 绑定、快捷键、[进程启动与唤醒](crow_overlay_app/platform/launcher.py)、跨进程框选权、[滚轮锁定与双击手势](crow_overlay_app/platform/wheel.py)、[凭据](crow_overlay_app/platform/vault.py)和[当前用户登录启动](crow_overlay_app/platform/startup.py) |
| [ocr](crow_overlay_app/ocr) | 管理 Tesseract，识别普通文字的行框和代码缩进 |
| [translate](crow_overlay_app/translate) | `engine.py` 选择线路，`transport.py` 调度请求，`custom.py` 适配接口，`deployment.py` 管理 Ollama 下载，`saved.py` 管理配置，`offline.py` 连接独立模型进程 |
| [code_reader](crow_overlay_app/code_reader) | 解读控制器、服务配置、原位授权、本地规则、流式处理和注释行映射 |
| [updates](crow_overlay_app/updates) | 正式版查询、每日检查、可取消下载与安装包校验 |
| [ui/host.py](crow_overlay_app/ui/host.py) | 每个主程序进程一个 `AppHost`，协调偏好订阅、更新、对话框和桌面伙伴 |
| [ui/core](crow_overlay_app/ui/core) | 主题、绘制、公共控件、[共享表单](crow_overlay_app/ui/core/forms.py)、菜单、[面板几何计算](crow_overlay_app/ui/core/geometry.py)、[浮条布局](crow_overlay_app/ui/core/tool_layout.py)和[自动隐藏](crow_overlay_app/ui/core/immersive.py) |
| [ui/overlay](crow_overlay_app/ui/overlay) | [OverlayController](crow_overlay_app/ui/overlay/controller.py) 让框选层、译文图层、浮条和卡片共用同一翻译会话。[TranslationFlow](crow_overlay_app/ui/overlay/flow.py) 管理画面扫描、后台结果和重试 |
| [ui/reader](crow_overlay_app/ui/reader) | [窗口装配](crow_overlay_app/ui/reader/window.py)、[交互绑定](crow_overlay_app/ui/reader/actions.py)、编辑器、[模型设置](crow_overlay_app/ui/reader/settings.py)、代码框选和[原位提示浮条](crow_overlay_app/ui/reader/hud.py) |
| [ui/dialogs](crow_overlay_app/ui/dialogs) | [分步引导](crow_overlay_app/ui/dialogs/welcome.py)、外观与伙伴选择器、[翻译器设置](crow_overlay_app/ui/dialogs/translator.py)、更新和使用反馈 |
| [ui/companion](crow_overlay_app/ui/companion) | [跨进程所有权](crow_overlay_app/ui/companion/manager.py)、桌面交互与角色绘制，[分开保存内嵌和预览偏好](crow_overlay_app/ui/companion/orb_store.py) |
| [tests](tests) · [packaging](packaging) | 单元测试、离线窗口验证、基准脚本与主程序和可选组件的构建脚本 |

Windows 11 x64、Python 3.12（含 Tk）及 OCR 运行库准备就绪后，在项目根目录运行。后两条命令会短暂显示示例窗口，验证单次和实时模式，无需访问在线翻译服务。

```powershell
py -3.12 -B -m unittest discover -s tests -p "test_*.py" -v
py -3.12 -B crow_overlay.pyw --verify --offline --single
py -3.12 -B crow_overlay.pyw --verify --offline
```

## 开源许可

[桌面伙伴的图片、动画与录音](packaging/companions/NOTICE.txt)随应用分发，不包含在源码的 MIT 授权内。

墨翎的自有代码采用 [MIT 许可证](LICENSE)，允许商用、修改和再分发。复制或分发软件的全部或实质性部分时，请保留版权和许可声明。

第三方组件和模型沿用各自的许可条款。详情见[构建与授权说明](docs/build.md)及主程序和离线包随附的声明文件。
