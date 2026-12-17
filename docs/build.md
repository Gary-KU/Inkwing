# 墨翎开发指南 · Build Inkwing

[简体中文](../README.zh-CN.md)　·　[English](../README.md)　·　[架构与实测](architecture.md)

## 从源码运行 · Run from source

Windows 11 x64，Python 3.12 x64（含 Tk）。下列示例均在仓库根目录使用 PowerShell。安装版已内置运行环境，普通用户可直接使用[正式版](https://github.com/Gary-KU/Inkwing/releases/tag/v1.3.2)。

Use PowerShell in the repository root on Windows 11 x64 with 64-bit Python 3.12 and Tk. The [release installer](https://github.com/Gary-KU/Inkwing/releases/tag/v1.3.2) already includes the runtime.

1. `Setup.cmd` 通过网络安装或复用 OCR 依赖，在 `%LOCALAPPDATA%\Programs\Crow Translate` 准备环境并启动翻译程序。该路径为兼容早期版本保留。调试本地代码前，请先退出已经运行的版本以释放快捷键。
2. 在源码树里启动时，可直接使用上一步生成的 Python 环境。也可使用包含 [requirements.txt](../requirements.txt) 依赖的独立 Python 3.12 环境。源码模式会在项目根目录或上述兼容目录的 `bin` 中查找 OCR 运行库。
3. 需要使用离线包时，将完整的 `offline` 目录放在项目根目录。EXE 安装版则放在 `CrowOverlay.exe` 旁。两个入口分别作为单实例运行。

Run `Setup.cmd` to fetch or reuse the OCR runtime, install dependencies in the legacy per-user Crow Translate location, and start Translate. Quit running copies before testing a checkout so they release the shortcuts. Use the environment below or your own Python 3.12 with [the project dependencies](../requirements.txt). Source builds look for OCR in the project root or the legacy `bin` directory. Place the optional `offline` directory at the repository root for source runs, or alongside `CrowOverlay.exe` for packaged runs.

```powershell
$Python = "$env:LOCALAPPDATA\Programs\Crow Translate\overlay-env\Scripts\python.exe"
& $Python -B crow_overlay.pyw --lang=zh
& $Python -B crow_code.pyw --lang=en
```

两个命令分别示范中文翻译窗口与英文代码解读窗口。语言参数仅影响新进程。也可用 `crow_overlay.pyw --code` 或 `Crow Code.cmd` 启动代码解读。添加 `--capture` 后立即进入代码框选。若启用原位提示，松手时会按当前授权提交代码文字。

Run either example to start a new process with a temporary language override. `crow_overlay.pyw --code` and `Crow Code.cmd` also launch Code Reader. Adding `--capture` opens code selection immediately. With inline consent enabled, releasing the selection submits recognized code to the authorized model.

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

准备带 PyInstaller 和项目依赖的 Python 环境、带 `runtime` 与 `notices` 的可信运行库目录，以及 Inno Setup 6.7 和简体中文语言文件。修改路径以匹配本机环境。构建脚本要求全新的输出目录，目录版会验证单次与实时模式。

Prepare a Python environment with PyInstaller and the project dependencies, a trusted distribution containing `runtime` and `notices`, and Inno Setup 6.7 with the Simplified Chinese language file. Adjust paths to match your setup. Use a fresh output directory. The [build script](../packaging/build.ps1) verifies both single and live translation in the frozen app.

```powershell
$MainPython = "$PWD\.venv\Scripts\python.exe"
$Runtime = "$env:LOCALAPPDATA\Programs\Crow Overlay"
$Chinese = "C:\Program Files (x86)\Inno Setup 6\Languages\ChineseSimplified.isl"
.\packaging\build.ps1 -Python $MainPython -RuntimeSource $Runtime -Output "$PWD\build-main"
ISCC "/DDistDir=$PWD\build-main\dist\CrowOverlay" "/DOutputDir=$PWD\release" "/DChineseFile=$Chinese" .\packaging\installer.iss
```

**首次启动验证**　用没有墨翎偏好的测试账户安装，保留最后一步的启动勾选。在欢迎页确认每天检查更新默认开启、登录时启动默认关闭。直接关闭后重开，再保存选择并确认下次启动跳过欢迎页。用已有偏好的账户验证升级保留原设置。

**First launch check** — Install under a test account with no Inkwing preferences and leave the launch option checked. Verify that daily checks are on and sign-in launch is off. Close without saving and reopen. Save your choices and confirm the next launch skips setup. Test upgrades separately with existing preferences.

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
py -3.12 -B packaging/update_manifest.py .\release\Inkwing-Setup-1.3.2-x64.exe .\release\notes.md
```

将主安装包、`SHA256SUMS.txt` 和 `Inkwing-update.json` 附加到同一正式版。仅在 GitHub API 限流、连接失败或超时时使用该清单。发布后测试从上一版本检查并下载，核对摘要，无需执行安装程序。

Upload the main installer, checksums and `Inkwing-update.json` together as assets of the matching stable tag. The updater tries the manifest only if the GitHub API times out, rate limits the client or cannot be reached. Verify discovery and download from the preceding version without launching setup.

## 第三方组件 · Credits

- OCR uses Tesseract from [Crow Translate 4.1.0](https://download.kde.org/stable/crow-translate/4.1.0/) and the English and Simplified Chinese data from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast). See the installed `notices` folder.
- The [OPUS-MT](https://github.com/Helsinki-NLP/OPUS-MT-train) models by Jörg Tiedemann and Santhosh Thottingal were packaged by Argos Translate under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The offline pack preserves the original model files and omits unused Stanza data. See `offline/notices/SOURCES.txt` and the model README files.
