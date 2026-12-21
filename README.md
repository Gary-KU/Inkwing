<div align="center">

**English** · [简体中文](README.zh-CN.md)

[![Inkwing — Read & translate in place. Watch the 25-second English demo.](docs/media/inkwing-en.png)][demo]

[**Download for Windows 11 x64**][setup] · [Offline language pack][pack] · [Release notes][release]

[**English demo · 25s**][demo] · [Bilingual demo · 48s][bilingual]

</div>

**Inkwing** translates text and explains code without making you switch apps. Draw a box around a paragraph in a PDF or a function in your editor. The translation appears over the original text. Code notes sit beside the lines they explain. Your files stay untouched.

[**Open source · MIT**](LICENSE) · Five interface languages · [Online and offline translation](#translation-engines) · [Bring your own model or API](#add-your-own-translator)

| Shortcut | What you can do |
| --- | --- |
| <kbd>Alt</kbd> + <kbd>X</kbd> | **Translate once.** Translate text in an image, a PDF or an app, even when you can’t copy it. |
| <kbd>Alt</kbd> + <kbd>Shift</kbd> + <kbd>X</kbd> | **Translate live.** Follow a changing log or status message. |
| <kbd>Alt</kbd> + <kbd>C</kbd> | **Explain code.** See notes beside the lines they describe. [Enable the shortcut in Code Reader](#code-reader) first. |

## Get started

Run the [Inkwing v1.4.1 installer][setup]. Choose **Browse** to select a writable local folder such as `D:\Apps\Inkwing`. For a new installation or a move, choose a new or empty folder. A folder containing only `Inkwing-Setup-*-x64.exe` installers also works. To update in place, keep the suggested installation folder. Select **Start Inkwing** on the last page. The installer includes Python and OCR for English and Simplified Chinese.

The first launch walks you through five choices.

1. **Language** — Select **System** to match your Windows display language, or choose **English**, **简体中文**, **繁體中文**, **日本語** or **한국어**. Code summaries and comments follow this choice.
2. **Appearance** — Preview **Daylight**, **Midnight** or **Parchment**. The setup window changes color as you choose.
3. **Desktop companion** — Choose Inkwing Crow or Naiwa, or keep **Off**. Selecting a character here is silent.
4. **Updates** — Daily checks are on by default. You decide when to download and install a release.
5. **Windows sign-in** — Turn this on to start Translate quietly in the background when you sign in. It’s off by default.

Go back to change any choice. Inkwing saves your settings only when you select **Get Started**. To revisit these choices, open **Updates & feedback → Welcome & setup…**.

**Using the floating button** — Drag to move it. Single-click to open or close the compact menu for translation, Code Reader, feedback, updates and companion settings. Double-click the button to close any open menu and play the character’s reaction once. Choose **Companion settings** to switch characters, mute sounds or hide the button. Screenshots and screen sharing can include the button, its open menu and its animation. The translation capture setting is independent.

<details>
<summary>Preview first-run setup</summary>

![Inkwing’s welcome screen and language selector](docs/media/welcome-en.png)

![Daylight, Midnight and Parchment previews](docs/media/appearance-en.png)

![The optional desktop companion in the setup wizard](docs/media/companion-en.png)

With **System** selected, Inkwing chooses a greeting from dozens of languages using your Windows regional format, falling back to your display language. It does this locally, without checking your IP address or using location services.

</details>

**For offline translation**, the pack automatically follows the main installation folder. Close Inkwing, install the [English ↔ Chinese pack][pack], then reopen Translate and choose **··· → Translation engine → Offline only** before selecting text.

**Try it here.** Press <kbd>Alt</kbd> + <kbd>X</kbd> and drag over the line below.

> 更新期间，请保持此窗口打开。

You should see “Keep this window open during the update.” Choose **Dual** to compare both languages, or **Inline** to read the translation in place. Press <kbd>Esc</kbd> to dismiss the overlay. For Chinese to English, choose **··· → Translate from / to → ZH → EN**.

![Inkwing switching between Dual and Inline for a Chinese update message](docs/media/preview-en.gif)

<details>
<summary>Upgrading, checking your download, or changing the interface language</summary>

- **Upgrading** — In v1.3.1 or later, choose **Updates & feedback → Check for updates…**. On v1.3.0 or earlier, save your work, exit both apps and run the [installer][setup]. Inkwing keeps your preferences, credentials and `CrowOverlay.exe` filename. If you already have settings, Inkwing skips the welcome screen. The v1.3.0 language pack still works.
- **Moving to a new folder** — Close Translate and Code Reader. Run the [installer][setup], choose **Browse**, select the new location and confirm the move. If the official v1.3.0 English ↔ Chinese pack is registered on your PC, setup verifies and moves it locally. No second download is needed.
- **If setup cannot verify the pack** — A damaged or unrecognized pack blocks the move. Keep the current folder to update in place. To move later, repair the pack using the [official installer][pack] and try again.
- **Verifying a download** — Both installers are unsigned. Run `Get-FileHash .\Inkwing-Setup-1.4.1-x64.exe` in PowerShell from the download folder and compare the result with the published [SHA-256 checksums][checksums]. Repeat for the offline pack if you downloaded it.
- **Installation** — Installation and optional sign-in launch apply only to your Windows account. The installer creates Start menu shortcuts only. You can uninstall the app and the language pack separately in **Installed apps**.
- **Language** — Choose **··· → Preferences → Language** in Translate or **Appearance → Language** in Code Reader. **System** uses English when your Windows display language is unsupported. Restart each app for changes to take effect. Translation direction, engine and OCR languages are independent of the interface language.
- **Missing characters** — If Chinese text appears as boxes, add **Chinese (Simplified) Supplemental Fonts** in Windows Optional features and restart Inkwing.

</details>

## Updates and feedback

Choose **Updates & feedback** from **···** in Translate or **Appearance** in Code Reader. You can also open **Software update** directly from the floating button to check now or turn daily checks on or off.

- **Welcome & setup…** lets you change the language and turn daily checks or sign-in launch on or off. A language change here takes effect the next time you open each app.
- **Check for updates…** lets you check GitHub for the latest stable release at any time. Automatic checks run daily by default. Turn off **Check daily** to stop them. Inkwing skips them when you choose **Offline only**, **OCR only** or **Custom service**. Checks send no screenshots, selected text, code or credentials.
- **You control installation.** Inkwing only downloads the installer when you ask and verifies its size and SHA-256 against GitHub’s release data. Save your work and close the other Inkwing window before confirming that you want to exit and open the installer. You can cancel before installation.
- **Send feedback…** opens an editor. Review the draft in your mail app and send it yourself. For a public report, choose GitHub. **Preview on GitHub** sends the text to GitHub in the browser URL. The issue becomes public when you submit it. Remove sensitive details first. Inkwing attaches no screenshots or logs.

## Translation views

| Toolbar | In the **··· → View** menu | Best for |
| --- | --- | --- |
| **Inline** | In place | Reading a paragraph where it appears. Use the left and right arrow keys to turn pages. Double-click the translation to dismiss it, even when pinned. |
| **Dual** | Bilingual | Checking names, numbers and wording against the original. Drag an edge or handle to adjust the selection. |
| **Card** | Card | Scrolling through a long passage. Double-click to copy the text. Hold <kbd>Space</kbd> while the card or toolbar has focus to see the original. |

**To adjust the selection**, right-click the selection, result or toolbar. Drag the frame to move it or drag a handle to resize it. Release to translate the adjusted area. A right-click during the initial drag clears the draft box for another try.

**To finish**, press <kbd>Esc</kbd>. If the translator settings or a menu is open, Esc closes the settings or goes back one menu level first. Switching to another app window ends the translation, even in live mode, with the toolbar pinned or with the camera on.

<details>
<summary>Toolbar, scrolling, screenshots and sound</summary>

Choose **···** to open the menu. While a translation is open, choose **Translate & read** to start a new selection or open Code Reader. **View & behavior** groups the three views, pinning, scrolling, screenshot visibility and the minimal overlay. Find themes, language, sound and [glossaries](#glossaries) in **Preferences**. **Updates & feedback** stays on the first page.

Use arrow keys to navigate, Enter to select, and Left or Esc to go back. If a menu spans several pages, scroll over it or press Page Up or Page Down.

**View & behavior → Scrolling after selection** has separate settings for **Before a result** and **After a result**. Each applies to the source window. Earlier preferences apply to the result stage.

- **Dismiss translation and scroll** is the default. The first wheel movement ends the translation and still scrolls the source window.
- **Lock scrolling** blocks the wheel in the source window.
- **Scroll and keep result** lets the page move and clears any in-place overlay from the old coordinates. Open **Card** or copy the preserved result. Live mode resumes reading the selected region.

These options cover standard Windows vertical and horizontal wheel messages. Scrollbars, keyboard navigation and some touchpad gestures can bypass them.

| Setting | What it does |
| --- | --- |
| Minimal overlay | Hides the toolbar in Inline view by default. Move near the selection or the toolbar’s last position to bring it back. |
| Pin position | Keeps the toolbar visible and the result open when you click elsewhere in the same window. Drag the bird, toolbar or card to move them together. |
| Include translations in screenshots | Off by default. Turn on the camera to include translations in screenshots, recordings and screen sharing. Opening the Windows snipping overlay with Win + Shift + S doesn’t count as switching windows. Menus, dialogs, Code Reader and inline notes can appear independently. Inkwing requests capture exclusion while you reveal an API key. |
| Appearance | Switch between Daylight, Midnight and Parchment without losing your place in the editor. |
| Completion sound | Off by default. Live translation plays the sound once per selection. Errors and cancellations stay silent. Code Reader shares this setting. |

</details>

## Glossaries

Choose **··· → Preferences → Glossaries** to control how Inkwing translates names and technical terms. The seven built-in packs cover English to Simplified Chinese. **Brands & places** and **Business English** are on by default. Enable **Software development**, **Electronics**, **Embedded systems**, **Artificial intelligence** or **Academic research** when you need them.

1. In **Card** view, click **Original**. Hold <kbd>Shift</kbd> and drag to select a term, then right-click the selected letters.
2. Choose **Keep original** to preserve a product name, or **Set translation…** to supply a preferred translation. If you selected translated text instead, choose **Add to dictionary…** and enter the original.
3. Save the entry for all domains or a specific pack. Personal entries take priority over matching pack entries on the next translation. A scoped entry applies only while its pack is enabled.

Use **Import pack…** for a [UTF-8 JSON, CSV or TSV glossary](packaging/glossaries/README.md). Exporting **My dictionary** includes all personal terms without their domain restrictions. Remove sensitive entries before sharing the file.

## Code Reader

![Inkwing adding English notes next to a Python function that looks up a cached value](docs/media/notes-en.png)

Open **Inkwing - Code Reader** from the Start menu. The built-in example works offline. To explain your own code, click the model name in the upper left and choose **Model settings…**.

**Read in place.** With Inline enabled, Alt + C places notes in free space beside the code. The controls fade away. Move over the selection or its notes to bring them back, or press Alt + C to dismiss. Mid-tone backgrounds get a contrast backing.

**Review first.** Choose **Capture code** or **Paste code**. Check indentation, correct any recognition errors and remove secrets before clicking **Explain**. Each request can contain up to 300 lines and 12,000 characters. **Show inline** places notes beside captured lines. Notes for pasted code stay in the reader.

**Show notes automatically.** Turn on **Alt + C** at the bottom of Code Reader, enable **Inline**, and confirm the provider and model. Press <kbd>Alt</kbd> + <kbd>C</kbd> and drag over a function. **Releasing the mouse sends the recognized code to that provider.** You can still use **Capture code** to review a selection first.

If a note doesn’t fit, choose **Open** beside the selection. Press <kbd>Alt</kbd> + <kbd>C</kbd> again or click **×** to dismiss the notes. Select the code again after scrolling.

<details>
<summary>Code providers and keyboard controls</summary>

| Provider | Setup |
| --- | --- |
| Codex | Uses your local Codex CLI sign-in. Fast mode on Sol and Astra may use additional quota. Reasoning and speed settings apply only to Inkwing’s code requests. |
| DeepSeek or Qwen | Enter your API key. The Qwen preset uses Alibaba Cloud’s Beijing endpoint. You can save keys for these presets in Windows Credential Manager. |
| Ollama | Start Ollama locally and choose **List models** to select an installed model. |
| Custom | Enter a Chat Completions endpoint and model. Custom Code Reader endpoints and keys last only for this session. |

Listing models doesn’t send code. The shortcut turns green when registered. Inkwing retries if another program has claimed it. Press Esc or right-click to cancel a selection. Hold Space to see the source, or double-click the annotated text to copy it. Use the bottom slider to adjust note opacity.

Inkwing can show up to three local hints while the model responds. It recognizes patterns such as null checks and bit masks without executing the code. Model results replace these hints. Clicks pass through inline notes to your editor.

</details>

## Translation engines

Use a public translation service, a model on your PC, or your own HTTPS server. Choose **··· → Translation engine** for both single and live translation. Switching engines with a selection open can send that text to the new service.

| Engine | Where your text goes |
| --- | --- |
| Automatic | Checks a local glossary, then tries Google or Mozhi, giving priority to a service that worked recently. If both are unavailable and time remains, it tries MyMemory. |
| Google, Mozhi or MyMemory | Uses only the selected route. Mozhi is a third-party relay at `mozhi.ducks.party` that forwards requests to Google. |
| Offline only (EN ↔ ZH) | Uses local entries and the OPUS-MT language pack. If the model is missing or translation fails, your text stays on your PC. |
| OCR only (offline) | Extracts text on your PC without translating it. No language pack required. |
| Custom service | Sends text only to the translator you configure. If it fails, Inkwing won’t switch to a built-in online service. |

Availability varies by region and network. **Automatic** can send text to all three online services. Both legacy automatic settings now use this mode.

- **Try offline first** becomes available after you install the language pack. Inkwing can still go online if local translation fails.
- **Prefer online for long technical texts** is off by default. With **Automatic** and the offline pack installed, turn it on under **Automatic options** to try online services first for long English passages identified as technical and translated into Chinese. This overrides **Try offline first** for those passages. If online translation fails, Inkwing tries the installed pack. Short texts and fixed engines keep their usual routes. Results and response times vary.
- **Race slow requests** is off by default. If the first service takes longer than about 550 ms, Inkwing may send the same text to both Google and Mozhi and use the first valid translation. MyMemory remains the last fallback.

Automatic results show the provider in the compact toolbar or card footer. Open **··· → Translation engine** to see all providers that supplied parts of the result.

### Refine a long selection locally

After selecting text, click the sparkle on the toolbar. The first use can download the 1.15 GB HY-MT model and runtime after you review the [Tencent license](https://huggingface.co/tencent/HY-MT1.5-1.8B-GGUF/blob/265b2e615a7dc9b06c435dc878829ad99a512ba2/License.txt). Refinement runs on your PC, gives the model only the terms matched in this selection, and checks numerical values before replacing the current result. Review translations for nuance and omissions. For a workflow that stays on your PC from the initial selection, choose **Offline only** or **OCR only** before capturing.

After setting up HY-MT, turn on **Prefer local HY-MT for long text** under **Translation engine → Automatic options** to show a quick result from the installed offline pack while HY-MT refines longer one-time selections in the background. This is off by default. Live translation keeps the usual automatic routing.

### Refine technical text after quick translation

Configure an Ollama or OpenAI-compatible model, switch to **Automatic**, then enable **Refine technical text after quick translation** in **Automatic options**. For a qualifying single selection, the offline pack provides the quick result while the configured service refines the same text. If the offline pack is absent, the OCR text is available while refinement runs. Failed refinement keeps any quick result. This route is off by default and has no fallback to built-in online services. If local HY-MT is also enabled, it takes precedence for long selections. A fast, non-reasoning model is recommended.

### Add your own translator

Open **Translation engine → Add translator…**. Choose a service and click **Test sample**. Inkwing sends only “The file is ready.” and shows the translation and response time. Click **Use service** to apply your settings. If the button says **Retranslate**, it will also submit the current selection.

| Service | How to connect |
| --- | --- |
| Ollama | Start [Ollama for Windows](https://ollama.com/download/windows) and choose **List models**. To download [TranslateGemma](https://ollama.com/library/translategemma), select 4B, 12B or 27B, review the terms and confirm. Inkwing shows the download and verification progress reported by Ollama. |
| OpenAI compatible | Enter a model ID and a `/v1` base URL or a full Chat Completions endpoint. A local server might use `http://127.0.0.1:8080/v1`. Inkwing sends an optional key in the Bearer header. |
| LibreTranslate | Enter a `/translate` URL such as `http://127.0.0.1:5000/translate`. If needed, supply a key for the JSON request body. No model name required. |
| Baidu and Youdao | Enter your application ID and secret from the provider console. The presets use the respective official HTTPS text APIs. |

**Remember** is off by default. Enable it and apply your settings to store a profile for that provider in Windows Credential Manager for your account, separately from Code Reader keys. Changing the endpoint clears the key field. To delete the saved profile, turn off **Remember** and apply. [Detailed setup guide in Chinese](docs/translators.md)

## Data and limitations

- **Screen capture** — Tesseract recognizes text locally. Inkwing sends text to the selected providers, never screenshots. Live mode can send new requests when the selection changes. Cancelling a request can’t retract text already sent or guarantee that billing stops.
- **Local processing** — Choose **Offline only** or **OCR only** before selecting sensitive text. Code Reader has its own provider settings. Custom translators require HTTPS except on loopback addresses. Inkwing blocks redirects. Ollama uses `127.0.0.1:11434`. Check whether your local service forwards requests elsewhere.
- **Glossary privacy** — Inkwing stores your personal terms, imported packs and pack choices in `%LOCALAPPDATA%\Inkwing\glossary.json` as plain text. Matching happens on your PC. A fully matched phrase can stay local. For partial matches, LLMs receive the original text with instructions containing only the matched terms. Conventional engines still receive numbered placeholders that Inkwing restores locally. Inkwing never uploads your whole dictionary. Unmatched text can still contain sensitive details.
- **Session history** — Translate keeps up to 20 recent translations in memory. Code Reader caches up to 12 explanations. Quitting each app clears its session. When switching between translation and code, the most recent selection takes priority.
- **Accuracy** — Inkwing checks the sentence context when OCR reads the English pronoun “I” as a vertical bar. Inline and Dual views try to keep names, versions, fractions, percentages and measurements together. Very narrow selections may still split long terms. Small type and mixed scripts can cause recognition errors. Check code, numbers and units against the original. Complex backgrounds can leave visible edges. Inkwing reports rate limits, exhausted quotas and timeouts separately. Live mode retries after the service recovers.

## Development and verification

Inkwing is a Python 3.12 desktop app built with Tk, Pillow and Windows 11 APIs. You can inspect the [translation routes](inkwing/translate/engine.py), [custom service requests](inkwing/translate/custom.py) and [code explanation logic](inkwing/code_reader/engine.py) directly.

[Architecture and benchmarks (Chinese)](docs/architecture.md)　·　[Build instructions](docs/build.md)　·　[Releases](https://github.com/Gary-KU/Inkwing/releases)

<details>
<summary>Source tree and module responsibilities</summary>

| Module or directory | Responsibility |
| --- | --- |
| [bootstrap.py](inkwing/bootstrap.py) | Both entry scripts share welcome and language setup, then dispatch to Translate, Code Reader or verification |
| [config](inkwing/config) | Interface languages, compatible preferences, provider presets and companion metadata |
| [platform](inkwing/platform) | Win32 bindings, hotkeys, [process launch and wake events](inkwing/platform/launcher.py), capture ownership, [wheel and double-click handling](inkwing/platform/wheel.py), [credentials](inkwing/platform/vault.py) and [sign-in launch](inkwing/platform/startup.py) |
| [ocr](inkwing/ocr) | Tesseract lifecycle, text line bounds and code indentation |
| [translate](inkwing/translate) | Routing in `engine.py`, scheduling in `transport.py`, pack storage in `glossary.py`, literal matching in `terms.py`, adapters in `custom.py`, Ollama downloads in `deployment.py`, opt-in profiles in `saved.py`, worker process access in `offline.py` |
| [code_reader](inkwing/code_reader) | Reader controller, provider profiles, inline consent, local hints, streaming and line mapping |
| [updates](inkwing/updates) | Stable release checks, daily schedule, cancellable downloads and installer verification |
| [ui/host.py](inkwing/ui/host.py) | One `AppHost` per running app process coordinates preference subscriptions, updates, dialogs and the desktop companion |
| [ui/core](inkwing/ui/core) | Theme tokens, drawing, controls, [shared forms](inkwing/ui/core/forms.py), menus, [panel geometry](inkwing/ui/core/geometry.py), [toolbar layout](inkwing/ui/core/tool_layout.py) and [auto-hide](inkwing/ui/core/immersive.py) |
| [ui/overlay](inkwing/ui/overlay) | [OverlayController](inkwing/ui/overlay/controller.py) connects the picker, overlay, toolbar and result card to one translation session. [TranslationFlow](inkwing/ui/overlay/flow.py) handles scans, worker results and retries |
| [ui/reader](inkwing/ui/reader) | [Window assembly](inkwing/ui/reader/window.py), [actions](inkwing/ui/reader/actions.py), editor, [model settings](inkwing/ui/reader/settings.py), code selection and [inline toolbar](inkwing/ui/reader/hud.py) |
| [ui/dialogs](inkwing/ui/dialogs) | [Guided setup](inkwing/ui/dialogs/welcome.py), theme and companion pickers, [translator settings](inkwing/ui/dialogs/translator.py), [glossaries](inkwing/ui/dialogs/glossary.py), updates and feedback |
| [ui/companion](inkwing/ui/companion) | [Ownership across processes](inkwing/ui/companion/manager.py), desktop interactions, artwork and [separate storage for the app and preview](inkwing/ui/companion/orb_store.py) |
| [tests](tests) · [packaging](packaging) | Unit tests, window checks, benchmarks, and builds for the main app and offline pack |

</details>

On Windows 11 x64, install Python 3.12, Tk and the OCR runtime using the [build guide](docs/build.md). Run these checks from the repository root. The last two open a sample window to test single and live translation offline.

```powershell
py -3.12 -B -m unittest discover -s tests -p "test_*.py" -v
py -3.12 -B crow_overlay.pyw --verify --offline --single
py -3.12 -B crow_overlay.pyw --verify --offline
```

## License

Inkwing’s own code is open source under the [MIT License](LICENSE). You can use it commercially, modify it and redistribute it. Include the copyright and permission notices in copies or substantial portions of the software.

The [companion media](packaging/companions/NOTICE.txt) are distributed separately from the MIT license. Third-party components and models retain their own licenses. See the [build and attribution notes](docs/build.md) and the notices bundled with the app and offline pack.

[setup]: https://github.com/Gary-KU/Inkwing/releases/download/v1.4.1/Inkwing-Setup-1.4.1-x64.exe
[pack]: https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-Offline-1.3.0-x64.exe
[demo]: https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-Kinetic-25s.mp4
[bilingual]: https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-1.3.0-48s.mp4
[checksums]: https://github.com/Gary-KU/Inkwing/releases/download/v1.4.1/SHA256SUMS.txt
[release]: https://github.com/Gary-KU/Inkwing/releases/tag/v1.4.1
