# 墨翎开发指南 · Build Inkwing

[简体中文](../README.zh-CN.md)　·　[English](../README.md)　·　[架构与实测](architecture.md)

## 从源码运行 · Run from source

Windows 11 x64，Python 3.12 x64（含 Tk）。下列示例均在仓库根目录使用 PowerShell。安装版已内置运行环境，普通用户可直接使用[正式版](https://github.com/Gary-KU/Inkwing/releases/tag/v1.3.12)。

Use PowerShell in the repository root on Windows 11 x64 with 64-bit Python 3.12 and Tk. The [release installer](https://github.com/Gary-KU/Inkwing/releases/tag/v1.3.12) already includes the runtime.

1. `Setup.cmd` 通过网络安装或复用 OCR 依赖，在 `%LOCALAPPDATA%\Programs\Crow Translate` 准备环境并启动翻译程序。该路径为兼容早期版本保留。调试本地代码前，请先退出已经运行的版本以释放快捷键。
2. 在源码树里启动时，可直接使用上一步生成的 Python 环境。也可使用包含 [requirements.txt](../requirements.txt) 依赖的独立 Python 3.12 环境。源码模式会在项目根目录或上述兼容目录的 `bin` 中查找 OCR 运行库。
3. 需要使用离线包时，将完整的 `offline` 目录放在项目根目录。EXE 安装版则放在 `CrowOverlay.exe` 旁。两个入口分别作为单实例运行。

Run `Setup.cmd` to fetch or reuse the OCR runtime, install dependencies in the legacy per-user Crow Translate location, and start Translate. Quit running copies before testing a checkout so they release the shortcuts. Use the environment below or your own Python 3.12 with [the project dependencies](../requirements.txt). Source builds look for OCR in the project root or the legacy `bin` directory. Place the optional `offline` directory at the repository root for source runs, or alongside `CrowOverlay.exe` for packaged runs.

```powershell
$Python = "$env:LOCALAPPDATA\Programs\Crow Translate\overlay-env\Scripts\python.exe"
& $Python -B crow_overlay.pyw --lang=zh
& $Python -B crow_code.pyw --lang=en
```

`--lang` 仅覆盖新进程的界面语言，不修改已保存的偏好。也可用 `crow_overlay.pyw --code` 或 `Crow Code.cmd` 启动代码解读。添加 `--capture` 后立即进入代码框选。若启用原位提示，松手时会按当前授权提交代码文字。

The `--lang` override applies only to the new process and leaves saved preferences unchanged. `crow_overlay.pyw --code` and `Crow Code.cmd` also launch Code Reader. Adding `--capture` opens code selection immediately. With inline consent enabled, releasing the selection submits recognized code to the authorized model.

| 参数 · Flag | 界面与代码解读 · Interface and code explanations |
| --- | --- |
| `--lang=zh` | 简体中文 · Simplified Chinese |
| `--lang=zh-Hant` | 繁體中文 · Traditional Chinese |
| `--lang=en` | English |
| `--lang=ja` | 日本語 · Japanese |
| `--lang=ko` | 한국어 · Korean |

## 离线验证 · Verify offline

以下命令用 `py -3.12`，请先确认该解释器已安装依赖。若仅在上一节的虚拟环境中安装了依赖，可把命令开头替换成 `& $Python`。窗口验证会短暂显示受控示例。外部翻译服务和模型供应商的可用性不在这些测试的范围内。

These commands assume the Python launcher selects an environment with the dependencies installed. Substitute `& $Python` for `py -3.12` if you use the environment above. Window checks briefly display a controlled example. They do not validate third-party service availability.

```powershell
py -3.12 -B -m unittest discover -s tests -p "test_*.py" -v
py -3.12 -B crow_overlay.pyw --verify --offline --single
py -3.12 -B crow_overlay.pyw --verify --offline
py -3.12 -B crow_overlay.pyw --test --offline
```

- `py -3.12 -B install.py --check` 核验兼容目录的识别数据并执行离线窗口验证。Checks the OCR data in the legacy source install and runs window verification.
- `py -3.12 -B -m tests.bench_translation --pack .\offline` 使用合成图像对比首次识别和重复输入，详见[基准方法](architecture.md#离线基准)。Runs the benchmark with synthetic samples and the local pack.
- `.\CrowOverlay.exe --verify --offline --local-pack` 在安装目录测试两个翻译方向。Checks both translation directions in the installed app directory.

## 主程序安装包 · Main installer

准备带 PyInstaller 和项目依赖的 Python 环境、带 `runtime` 与 `notices` 的可信运行库目录，以及 Inno Setup 6.7.3。调整下方路径，使用全新的输出目录。构建脚本会验证打包后的单次和实时翻译。

Prepare a Python environment with PyInstaller and the project dependencies, a trusted distribution containing `runtime` and `notices`, and Inno Setup 6.7.3. Adjust the paths and use a fresh output directory. The [build script](../packaging/build.ps1) verifies both single and live translation in the frozen app.

**内置词库 · Bundled glossaries**

[七套词库](../packaging/glossaries/README.md)随主程序分发，无需安装中英离线包。打包时保留 `packaging/glossaries/` 下的七个 UTF-8 JSON 文件。验证安装版时，在「偏好设置 → 术语扩展」确认七套词库都能列出。个人词典和导入的词库属于当前用户，位于 `%LOCALAPPDATA%\Inkwing\glossary.json`，请勿打包。

Include all seven UTF-8 JSON files under [packaging/glossaries](../packaging/glossaries/README.md) in the main app. They work independently of the offline translation pack. Verify that **Preferences → Glossaries** lists seven built-in packs in the frozen app. Keep the per-user file `%LOCALAPPDATA%\Inkwing\glossary.json` out of the distribution.

**五语安装向导 · Installer languages**

英文、日文和韩文随编译器提供。简体中文使用 `/DChineseFile`，繁体中文使用可选的 `/DTraditionalFile`。下例同时传入两份语言文件，路径可自行指定。

The compiler includes English, Japanese and Korean. To build the five-language installer, supply [ChineseSimplified.isl](https://github.com/jrsoftware/issrc/blob/is-6_7_3/Files/Languages/Unofficial/ChineseSimplified.isl) and [ChineseTraditional.isl](https://github.com/jrsoftware/issrc/blob/is-6_7_3/Files/Languages/Unofficial/ChineseTraditional.isl) from the matching Inno Setup source tree. Omit `/DTraditionalFile` to leave Traditional Chinese out of the installer.

```powershell
$MainPython = "$PWD\.venv\Scripts\python.exe"
$Runtime = "$env:LOCALAPPDATA\Programs\Crow Overlay"
$Chinese = "C:\Program Files (x86)\Inno Setup 6\Languages\ChineseSimplified.isl"
$Traditional = "C:\Program Files (x86)\Inno Setup 6\Languages\ChineseTraditional.isl"
.\packaging\build.ps1 -Python $MainPython -RuntimeSource $Runtime -Output "$PWD\build-main"
$Tools = New-Item -ItemType Directory -Path "$PWD\build-main\pack-tools"
ISCC /DRelocatePack "/DChineseFile=$Chinese" "/DOutputDir=$($Tools.FullName)" .\packaging\offline.iss
if ($LASTEXITCODE) { throw "Offline pack helper build failed" }
$Restore = (Resolve-Path -LiteralPath "$($Tools.FullName)\Inkwing-Restore-Pack.exe").Path
ISCC "/DDistDir=$PWD\build-main\dist\CrowOverlay" "/DOutputDir=$PWD\release" "/DChineseFile=$Chinese" "/DTraditionalFile=$Traditional" "/DRestoreExe=$Restore" .\packaging\installer.iss
if ($LASTEXITCODE) { throw "Main installer build failed" }
```

先用 `/DRelocatePack` 编译[离线包脚本](../packaging/offline.iss)，再用 `/DRestoreExe` 将生成的 `Inkwing-Restore-Pack.exe` 的绝对路径传给[主安装脚本](../packaging/installer.iss)。迁移助手内嵌在主安装包中，不单独发布。构建主安装包时无需重新打包模型。主程序同时包含 `packaging/companions` 中的角色图、透明动画、原始音量的 WAV 和素材声明。

Compile [offline.iss](../packaging/offline.iss) with `/DRelocatePack` first. Pass the absolute path to `Inkwing-Restore-Pack.exe` to [installer.iss](../packaging/installer.iss) via `/DRestoreExe`. The main installer embeds this helper. Building it requires no model rebuild or separate helper download. The app also includes the character sheet, transparent animation, original WAV and media notice from `packaging/companions`.

<a id="relocation"></a>

### 安装与迁移 · Installation and relocation

- **目标目录**　交互式向导始终显示目录选择页。新装或换目录时，选本机可写的新目录、空目录或仅含 `Inkwing-Setup-*-x64.exe` 的目录。原地升级保留原路径。
- **中英离线包**　确认迁移后，向导在本机暂存已注册的官方 v1.3.0 离线包，并逐一校验 141 个文件的 SHA-256。新主程序安装成功后，向导卸载旧包并从暂存文件装回新位置，无需下载。离线包保留独立的卸载入口。损坏或未知的离线包会阻止迁移，仍可原地升级。
- **静默迁移**　先退出翻译和代码解读。`/DIR` 指定目标目录。更换已有安装的位置时，还必须用 `/MOVEFROM` 指定与当前账户安装记录严格匹配的旧绝对路径。仅传 `/DIR` 无法迁移。测试时请隔离主程序与离线包的 AppId、启动项和快捷方式。

- **Destination** — Interactive setup always shows the folder page. For a fresh install or a move, choose a writable local folder that is new, empty or contains only `Inkwing-Setup-*-x64.exe` installers. Keep the current folder for an in-place upgrade.
- **Offline pack** — After confirmation, setup stages the registered official v1.3.0 English ↔ Chinese pack locally and verifies the SHA-256 of each of its 141 files. Once the new app is installed, setup uninstalls the old pack and restores it from the staged files. No download is required. Windows keeps a separate uninstall entry for the pack. A damaged or unknown pack blocks relocation. In-place upgrades still work.
- **Silent move** — Close Translate and Code Reader. Use `/DIR` for the destination. Moving an existing installation also requires `/MOVEFROM` with the exact absolute path registered for the current user. Setup refuses a move with `/DIR` alone. For testing, isolate both AppIds, the startup entry and shortcuts.

```powershell
.\release\Inkwing-Setup-1.3.12-x64.exe /VERYSILENT /NORESTART /DIR="D:\Apps\Inkwing" /MOVEFROM="C:\Apps\Inkwing"
```

**首次启动验证**　用没有墨翎偏好的测试账户安装，保留最后一步的启动勾选。逐步检查五种语言、三套外观、桌面伙伴（默认关闭）、每天检查更新（默认开启）和登录时启动（默认关闭）。返回上一步修改，直接关闭后重开，确认点击「开始使用」前不保存。保存后验证下次启动跳过向导。用已有偏好的账户验证升级保留原设置。

**First launch check** — Install under a test account with no Inkwing preferences and leave the launch option checked. Check the five languages, three themes, companion choices (off by default), daily checks (on) and sign-in launch (off). Go back to change a choice, then close and reopen to confirm that nothing was saved. Select **Get Started** and verify that the next launch skips setup. Test upgrades separately with existing preferences.

## 中英离线包 · Offline EN ↔ ZH pack

在单独的 Python 3.12 x64 打包环境里运行下列命令。把这三个输入放到 `models` 目录。构建时会验证归档、模型权重与运行库的校验值。

Use a separate Python 3.12 x64 environment for the optional worker. Place these inputs in `models`. The scripts check the archives, weights and runtime files before packaging.

| 输入文件 · Input | 来源 · Source |
| --- | --- |
| `en_zh.argosmodel` | [Argos Translate 1.9 · English → Chinese](https://argos-net.com/v1/translate-en_zh-1_9.argosmodel) |
| `zh_en.argosmodel` | [Argos Translate 1.9 · Chinese → English](https://argos-net.com/v1/translate-zh_en-1_9.argosmodel) |
| `intelopenmp.redist.win.2025.3.0.640.nupkg` | [Intel OpenMP · Windows](https://api.nuget.org/v3-flatcontainer/intelopenmp.redist.win/2025.3.0.640/intelopenmp.redist.win.2025.3.0.640.nupkg) |

```powershell
python -m pip install PyInstaller==6.22.3 pyinstaller-hooks-contrib==2026.11
python -m pip install --require-hashes --no-deps -r packaging/requirements-offline.txt
python -B packaging/build_offline.py --models .\models --output .\build-worker
python -B packaging/stage_offline.py --offline .\build-worker\offline --stage .\staged --notices "$Runtime\notices" --intel .\models\intelopenmp.redist.win.2025.3.0.640.nupkg
ISCC "/DOfflineDir=$PWD\staged" "/DOutputDir=$PWD\release" "/DChineseFile=$Chinese" .\packaging\offline.iss
```

[准备脚本](../packaging/stage_offline.py)要求与打包模型进程相同的 Python 和 PyInstaller 环境，以及与主程序运行库版本配套的许可文件。它排除本地安装记录，生成第三方声明和文件校验清单。发布前应对安装包内的程序与离线组件做双向推理验证。

The staging step needs the same Python and PyInstaller environment as the worker build, plus matching main-app notices. It omits local installation records and generates third-party notices and checksums. Verify both directions with the packaged app and offline worker before releasing.

## 发布更新 · Publish an update

在主应用的 `__version__`、`packaging/version.txt` 与 `packaging/installer.iss` 中同步版本号。完成主安装包构建后，在发布目录放入本次发布说明 `notes.md`，生成备用更新清单。

Keep the application version, Windows version resource and main installer version in sync. Save the release notes as UTF-8 text and generate the fallback manifest from the final installer.

```powershell
py -3.12 -B packaging/update_manifest.py .\release\Inkwing-Setup-1.3.12-x64.exe .\release\notes.md
```

将主安装包、`SHA256SUMS.txt` 和 `Inkwing-update.json` 附加到同一正式版。仅在 GitHub API 限流、连接失败或超时时使用该清单。发布后测试从上一版本检查并下载，核对摘要，无需执行安装程序。

Upload the main installer, checksums and `Inkwing-update.json` together as assets of the matching stable tag. The updater tries the manifest only if the GitHub API times out, rate limits the client or cannot be reached. Verify discovery and download from the preceding version without launching setup.

## 第三方组件 · Credits

- OCR uses Tesseract from [Crow Translate 4.1.0](https://download.kde.org/stable/crow-translate/4.1.0/) and the English and Simplified Chinese data from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast). See the installed `notices` folder.
- The [OPUS-MT](https://github.com/Helsinki-NLP/OPUS-MT-train) models by Jörg Tiedemann and Santhosh Thottingal were packaged by Argos Translate under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The offline pack preserves the original model files and omits unused Stanza data. See `offline/notices/SOURCES.txt` and the model README files.
