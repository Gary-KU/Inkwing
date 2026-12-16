<div align="center">

[简体中文](README.md)　/　**English**

[![Inkwing · Download the 36-second bilingual demo](docs/media/inkwing.png)](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-1.3.0.mp4)

# Inkwing · 墨翎

**Read translations over the original text and notes beside your code.**

Windows 11 x64　·　English and Chinese UI　·　Optional offline translation

[**Download v1.3.0**](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-Setup-1.3.0-x64.exe)　·　[Offline EN ↔ ZH pack](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-Offline-1.3.0-x64.exe)　·　[36-second demo ↗](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/Inkwing-1.3.0.mp4)　·　[Checksums](https://github.com/Gary-KU/Inkwing/releases/download/v1.3.0/SHA256SUMS.txt)

</div>

Inkwing (formerly Crow Overlay) adds a temporary layer over the app you're using. Select a paragraph in a PDF, a terminal error or a function in your editor. Close the layer to return to the original view. Your files stay untouched.

| What you want to do | Shortcut | What happens |
| --- | --- | --- |
| Translate a selection | <kbd>Alt</kbd> + <kbd>X</kbd> | Switch between in-place translation, a bilingual view and a scrollable card |
| Follow a changing log | <kbd>Alt</kbd> + <kbd>Shift</kbd> + <kbd>X</kbd> | Refresh the translation when the selected area changes |
| Understand a function | <kbd>Alt</kbd> + <kbd>C</kbd> | Enable the shortcut in Code Reader, then review captured code or opt into automatic inline notes |

> [!TIP]
> **Try selecting this line**　`更新期间，请保持此窗口打开。`
> Choose **Inline** to see the translation in place, then **Dual** to compare it with the original. Double-click the in-place translation to dismiss it. You can also press <kbd>Esc</kbd>.

## Install or upgrade

1. Save anything you need from the current session, then quit both Translate and Code Reader. The installers are unsigned. Use PowerShell’s `Get-FileHash` to compare their SHA-256 hashes with the checksums above.
2. Run the main installer. It includes Python, OCR and recognition data for English and Chinese. For offline translation, install the optional pack next, while Inkwing is closed.
3. Open **Inkwing - Translate** or **Inkwing - Code Reader** from the Windows Start menu. Installation is per user, with no desktop shortcut or automatic startup. The app and the offline pack have separate entries in Windows **Installed apps**.

**Language** follows the Windows display language by default. Chinese systems use Simplified Chinese. All others use English. Open **Language / 界面语言** under **···** on the translation toolbar or in Code Reader’s appearance menu. Both apps read your choice on their next launch. Code explanations follow the interface language. Choose the translation direction separately under **Translate from / to**.

If Chinese text appears as boxes, add **Chinese (Simplified) Supplemental Fonts** in Windows Optional features and restart Inkwing.

**Upgrading from Crow Overlay** preserves your settings, credentials, installation path, shortcuts and the `CrowOverlay.exe` filename. The repository has moved to [Gary-KU/Inkwing](https://github.com/Gary-KU/Inkwing).

## Three ways to read a translation

![Switching between a translation in place and a bilingual comparison](docs/media/preview.gif)

- **Inline** draws translated text over the original. It samples nearby pixels to restore the background and fits paragraphs to the original column. Use the arrow keys to turn pages. Double-click inside the translation to end the session, even when pinned.
- **Dual** keeps the source visible and shows a dark frosted panel beside it. Drag a handle or an edge to adjust the selection. Open the card for longer passages.
- **Card** lets you scroll and double-click to copy the displayed text. With the toolbar or card focused, hold Space to peek at the original.

<details>
<summary>Toolbar, scrolling, screenshots and sound</summary>

Right-click the toolbar or click **···**. Navigate with the arrow keys, press Enter to select, and press Left or Esc to go back.

| Setting | Behavior |
| --- | --- |
| Minimal overlay | On by default. Move near the selection or the toolbar’s previous position to bring it back |
| Pin position | Keep the toolbar visible and the result open when you click elsewhere. Drag the crow, toolbar or card to move the group |
| Lock scrolling after selection | On by default. Blocks wheel scrolling over the window under the selection’s center. Keyboard navigation, scrollbars and some touchpad gestures can still move the source |
| Include translations in screenshots | Off by default. When the camera is highlighted, screenshots, recordings and screen sharing may include translations. Close with Esc or ×. Code Reader and settings keep their own capture policy |
| Appearance | Choose Daylight, Midnight or Parchment without losing editor content, cursor position or scroll position |
| Completion sound | Off by default. Also available in Code Reader. Live translation plays it once per selection. Cancellations and errors stay silent |

</details>

## Translation engines

Use **··· → Translation engine** for both single and live translation. Changing engines with a selection open can send its text to the new service.

| Mode | Where the text goes |
| --- | --- |
| Automatic | Tries Google or Mozhi, favoring a recent successful route. MyMemory is the final fallback when both are unavailable and time remains |
| Google, Mozhi or MyMemory | Only the chosen route. Mozhi is a third-party relay at `mozhi.ducks.party` that uses Google |
| Offline only (EN ↔ ZH) | Uses a local glossary and the optional OPUS-MT pack. Missing models, unsupported input and inference failures never trigger an online fallback |
| OCR only (offline) | Extracts the text on your PC. No translation model needed |
| Custom service | Uses only the configured translator. Errors and missing settings never trigger public fallback services |

Both older automatic preferences now select **Automatic**. This means all three services may receive text. Two optional settings let you tune the behavior.

- **Try offline first** appears after you install the offline pack. It can still go online if local translation fails.
- **Race slow requests** is off by default. If the first route takes about 550 ms, the same text may reach both Google and Mozhi. The first valid reply wins. MyMemory still waits for both routes to fail or become unavailable.

### Add your own translator

Choose **Translation engine → Add translator…**. Click **Test sample** to translate only `The file is ready.` and see the response time. Choose **Use service** when ready. If the button reads **Retranslate**, it will also submit the current selection.

| Service | How to connect |
| --- | --- |
| Ollama | Start [Ollama for Windows](https://ollama.com/download/windows) and click **List models**. You can also select [TranslateGemma](https://ollama.com/library/translategemma) 4B, 12B or 27B. Review the terms and confirm the download. Inkwing shows Ollama’s download and verification progress and waits for final success |
| OpenAI compatible | Supply a model ID and a `/v1` base URL or full Chat Completions endpoint. For example, a local server might use `http://127.0.0.1:8080/v1`. A key, if supplied, goes in the Bearer header |
| LibreTranslate | Supply the `/translate` URL, such as `http://127.0.0.1:5000/translate`. If needed, the key goes in the JSON request body. No model name required |

**Remember** is off by default. Turning it on and applying stores one translator profile in the current user’s Windows Credential Manager, separately from Code Reader keys. Changing the endpoint clears the key field. Turn off **Remember** and apply to delete the saved profile. [Detailed setup guide in Chinese](docs/translators.md)

## Code Reader

![Temporary notes explaining a cache lookup in place](docs/media/notes.png)

Click the model name in the upper left and choose **Model settings…**. The example works offline. New explanations require a configured provider.

**Review first.** Use **Capture code** or **Paste code**, check indentation and punctuation, and remove sensitive information before clicking **Explain**. The limit is 300 lines and 12,000 characters per request. Use **Show inline** to place notes next to captured lines. Pasted text has no screen coordinates, so its notes stay in the reader.

**Read notes in place.** Enable <kbd>Alt</kbd> + <kbd>C</kbd> and **Inline** in the reader. Once you authorize a service and model, **releasing a shortcut selection sends the recognized code to that service**. If there is little space, click **Open** beside the selection. Press the shortcut again or click × to dismiss. The reader’s **Capture code** button still allows review first.

<details>
<summary>Providers, shortcut behavior and local hints</summary>

| Provider | Setup |
| --- | --- |
| Codex | Uses your local Codex CLI sign-in. Optional Fast mode on Sol and Astra may consume additional quota. Reasoning and speed choices affect Inkwing’s code requests only |
| DeepSeek or Qwen | Enter the provider key. The Qwen preset uses Alibaba Cloud’s Beijing endpoint. You can remember these keys by preset endpoint in Windows Credential Manager |
| Ollama | Start the local service and use **List models** to select an installed model |
| Custom | Enter a Chat Completions endpoint and model. Custom Code Reader endpoints and keys last only for this session |

Listing models does not send code. The shortcut turns green when registered and retries if another program owns it. Esc or right-click cancels selection. Hold Space to see the source, or double-click the annotated text to copy it. The bottom slider controls note opacity.

Local rules can show up to three early hints for patterns such as null checks, bit masks and Python expressions. They never run the code. Model results replace the hints. Inline notes let clicks pass through. Select again after scrolling.

</details>

## Data and limitations

- **Screenshots stay on your PC.** Tesseract performs OCR locally. Online translators and code providers receive text according to your settings. Live mode may send new requests as the selected area changes. Cancellation cannot retract sent text or guarantee that charges stop.
- **For local-only text processing**, select **Offline only** or **OCR only** before making a selection. Translation preferences do not control Code Reader. Custom remote translators require HTTPS. Plain HTTP is limited to loopback, and redirects are blocked. Ollama uses `127.0.0.1:11434`. Check whether your local service forwards data elsewhere.
- **Session data** includes up to 20 recent translations and 12 cached code explanations in the respective app’s memory. Exiting that app clears the data. The most recent capture takes precedence when switching between translation and code.
- **OCR and networking** can affect results. Check small text, mixed scripts, code, units and numbers. Complex backgrounds may leave visible edges. Inkwing distinguishes rate limits, depleted quota and timeouts. Live mode retries after a service recovers.

## Development and verification

[Architecture and previous benchmarks (Chinese)](docs/architecture.md)　·　[Build instructions](docs/build.md)　·　[Releases](https://github.com/Gary-KU/Inkwing/releases)

| Directory | Responsibility |
| --- | --- |
| [config](crow_overlay_app/config) | UI language, English catalog, compatible preferences and provider presets |
| [platform](crow_overlay_app/platform) | Win32 bindings, hotkeys, wake events, capture ownership, wheel and double-click handling in `wheel.py`, credentials in `vault.py` |
| [ocr](crow_overlay_app/ocr) | Tesseract lifecycle, text line bounds and code indentation |
| [translate](crow_overlay_app/translate) | Routing in `engine.py`, scheduling in `transport.py`, adapters in `custom.py`, Ollama downloads in `deployment.py`, opt-in profiles in `saved.py`, worker process access in `offline.py` |
| [code_reader](crow_overlay_app/code_reader) | Reader controller, provider profiles, inline consent, local hints, streaming and line mapping |
| [ui](crow_overlay_app/ui) | Menus in `actions.py`, shared `forms.py`, settings in `reader_settings.py` and `translator.py`, panel geometry in `geometry.py`, toolbar rectangles in `tool_layout.py`, fading in `immersive.py`, inline toolbar in `hud.py` |
| [tests](tests) · [packaging](packaging) | Unit tests, window checks, benchmarks, and builds for the main app and offline pack |

From the project root on Windows 11 x64 with Python 3.12, Tk and the OCR runtime installed, run the following commands. The last two briefly display a sample window and check single and live translation without contacting an online translator.

```powershell
py -3.12 -B -m unittest discover -s tests -p "test_*.py" -v
py -3.12 -B crow_overlay.pyw --verify --offline --single
py -3.12 -B crow_overlay.pyw --verify --offline
```
