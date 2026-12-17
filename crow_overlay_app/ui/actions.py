"""Tk commands shared by the translation toolbar, card and menu."""

import re
import subprocess
import sys
import time
import tkinter as tk
from pathlib import Path

from crow_overlay_app.config import settings
from crow_overlay_app.config.language import ui
from crow_overlay_app.paths import CODE_ENTRY
from crow_overlay_app.platform import shortcut, win32
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import offline
from crow_overlay_app.translate.workers import OPTIONS
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.preferences import language_row, sound_row
from crow_overlay_app.ui.theme import THEMES
from crow_overlay_app.ui.updater import support_row


class OverlayActions:
    def open_code(self, capture: bool = False, ticket: int | None = None) -> None:
        # The reader owns its own Tk loop, OCR instance and model process.

        """Wake the reader or start a separate Tk process with the current ticket."""
        if capture:
            if ticket is None:
                ticket = self.captures.request(True)
            if ticket != self.captures.current():
                return
            self.stop()
        else:
            if self.translator_settings is not None:
                self.translator_settings.close()
            if self.session.phase == "run" and self.session.view_mode == pr.DUAL:
                # Keep live translations running without shading the code reader.
                self.allow_shade = False
                self.veil.withdraw()
                self.rim.withdraw()
        try:
            if capture:
                if win32.notify(shortcut.READER_CAPTURE_EVENT):
                    return
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            args = (
                [sys.executable, "--code"]
                if getattr(sys, "frozen", False)
                else [str(pythonw if pythonw.exists() else sys.executable), "-B", str(CODE_ENTRY)]
            )
            if capture:
                args.extend(("--capture", "--ticket=" + str(ticket)))
            subprocess.Popen(args, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            from tkinter import messagebox

            messagebox.showerror(
                ui("墨翎"), ui("无法启动代码解读，请检查安装目录。"), parent=self.bar
            )

    def click(self, event: tk.Event) -> None:
        tool = self.tool_at(event.x, event.y)
        if tool in pr.MODES:
            self.switch_view(tool)
        elif tool in ("prev", "next"):
            self.turn_page(-1 if tool == "prev" else 1)
        elif tool == "capture":
            self.toggle_capture()
        elif tool == "copy" and self.session.answer:
            self.copy_text(self.session.answer)
        elif tool == "close":
            if self.session.phase == "idle":
                self.bar.withdraw()
            else:
                self.stop()
        elif tool in ("bird", "menu"):
            self.open_options(event)
        elif tool == "history":
            self.recent()
        elif tool == "code" and self.code_ready:
            if self.session.phase == "idle":
                self.bar.withdraw()
            self.open_code(True)
        elif tool in ("single", "live"):
            self.begin(tool == "live")
        elif tool == "lang":
            self.language_menu()
        elif tool == "swap":
            self.swap()
        elif tool == "retry":
            if not self.session.live and self.session.busy:
                return
            if not self.session.live and self.session.cached:
                self.choose(self.session.direction)
                return
            self.session.paused = not self.session.paused if self.session.live else False
            self.invalidate()
            self.session.busy = False
            self.session.last = None
            self.paint("")
            if self.session.paused and not self.session.answer:
                self.wait_view()
                self.paint()
            if not self.session.paused:
                self.scan(self.session.epoch)
        elif tool == "pin":
            self.pin()

    def change_engine(self, name: str) -> None:
        self.mouse_was_down = True
        if name == tr.CUSTOM and not self.workers.service:
            self.open_translator()
            return
        if name == self.session.engine:
            if self.session.phase == "run" and self.session.cached and not self.session.busy:
                self.choose(self.session.direction)
            return
        try:
            if self.policy.persist:
                tr.save_engine(name)
        except OSError:
            self.show_tip(ui("无法保存引擎设置"))
            return
        self.activate_engine(name)

    def activate_engine(self, name: str) -> None:
        """Change the selected destination and supersede any previous request."""
        self.session.engine = name
        self.buttons[3].configure(text=ui("引擎 · ") + ui(name))
        if self.session.phase == "run":
            if self.session.cached:
                self.choose(self.session.direction)
            else:
                self.invalidate()
                self.session.busy = False
                self.session.last = None
                self.scan(self.session.epoch)

    def open_translator(self) -> None:
        from crow_overlay_app.ui.translator import TranslatorSettings

        if self.translator_settings is not None:
            self.translator_settings.win.lift()
            self.translator_settings.win.focus_force()
            return
        self.translator_settings = TranslatorSettings(self)

    def engine_popup(self) -> None:
        button = self.buttons[3]
        self.menu.open(
            self.engine_rows(),
            self.appearance,
            button.winfo_rootx(),
            button.winfo_rooty() + button.winfo_height() + 5,
        )

    def engine_rows(self) -> list[dict]:
        available = offline.installed()
        labels = {
            tr.CUSTOM: "自定义翻译器",
            tr.OFFLINE_PACK: "仅本机翻译（中英）" if available else "仅本机翻译（未安装）",
            tr.AUTO: "自动切换",
            "MyMemory": "MyMemory（第三方在线）",
            "仅识别文字": "仅识别文字（离线）",
        }
        profile = getattr(getattr(self, "workers", None), "service", None)
        details = {tr.AUTO: "Google / Mozhi / MyMemory"}
        if profile:
            details[tr.CUSTOM] = profile.kind
        rows = [
            dict(
                kind="radio",
                label=labels.get(n, n),
                detail=details.get(n, ""),
                disabled=n == tr.OFFLINE_PACK and not available,
                selected=n == self.session.engine,
                command=lambda n=n: self.change_engine(n),
            )
            for n in tr.ENGINES
            if n != tr.CUSTOM or profile or self.session.engine == tr.CUSTOM
        ]
        rows.extend(
            [
                dict(kind="separator"),
                dict(
                    label="接入翻译器…",
                    detail="本地模型 / API",
                    icon="engine",
                    command=lambda: self.open_translator(),
                ),
            ]
        )
        if self.session.engine == tr.AUTO:
            enabled = tr.early_fallback_enabled()

            def toggle() -> None:
                try:
                    settings.write_flag(settings.EARLY_MOZHI, not enabled)
                except OSError:
                    self.show_tip(ui("无法保存并行加速设置"))

            rows.append(dict(kind="separator"))
            if available:
                local_first = settings.read_flag(settings.OFFLINE_FIRST)

                def prefer_local() -> None:
                    try:
                        settings.write_flag(settings.OFFLINE_FIRST, not local_first)
                    except OSError:
                        self.show_tip(ui("无法保存本机优先设置"))
                        return
                    self.change_engine(tr.AUTO)

                rows.append(
                    dict(
                        kind="check",
                        label="本机优先",
                        detail="失败后联网",
                        selected=local_first,
                        command=prefer_local,
                    )
                )
            rows.append(
                dict(
                    kind="check",
                    label="慢时并行发送",
                    detail="Google + Mozhi",
                    selected=enabled,
                    command=toggle,
                )
            )
        return rows

    def view_rows(self) -> list[dict]:
        return [
            dict(
                kind="radio",
                label=n,
                selected=n == self.session.view_mode,
                command=lambda n=n: self.switch_view(n),
            )
            for n in pr.MODES
        ]

    def language_rows(self) -> list[dict]:
        rows = [
            dict(
                kind="radio",
                label=option[0],
                selected=index == self.session.direction,
                command=lambda index=index: self.choose(index),
            )
            for index, option in enumerate(OPTIONS)
        ]
        if self.session.phase == "run":
            rows.extend([dict(kind="separator"), dict(label="交换翻译方向", command=self.swap)])
        return rows

    def style_rows(self) -> list[dict]:
        return [
            dict(
                kind="radio",
                label=n,
                selected=n == self.appearance,
                command=lambda n=n: self.choose_theme(n),
            )
            for n in THEMES
        ]

    def toggle_capture(self) -> None:
        self.capture_choice.set(not self.capture_choice.get())
        self.change_capture()

    def toggle_option(self, key: str) -> None:
        enabled = not (self.scroll_enabled if key == settings.LOCK_SCROLL else self.immersive)
        try:
            if self.policy.persist:
                settings.write_flag(key, enabled)
        except OSError:
            from tkinter import messagebox

            messagebox.showwarning(
                ui("墨翎"), ui("无法保存选项，已保留原来的设置。"), parent=self.bar
            )
            return
        if key == settings.LOCK_SCROLL:
            self.scroll_enabled = enabled
            if self.session.phase == "run" and self.policy.wheel:
                self.scroll_lock.enable(enabled)
        else:
            self.immersive = enabled
            self.reset_bar()

    def menu_rows(self) -> list[dict]:
        rows = [
            dict(label="单次翻译", shortcut="Alt + X", command=lambda: self.begin(False)),
            dict(label="实时翻译", shortcut="Alt + Shift + X", command=lambda: self.begin(True)),
        ]
        if self.code_ready:
            rows.append(dict(label="代码解读", command=self.open_code))
        if self.session.phase == "run":
            rows.append(
                dict(label="固定位置", kind="check", selected=self.session.locked, command=self.pin)
            )
        rows.extend(
            [
                dict(kind="separator"),
                dict(
                    label="翻译引擎",
                    kind="cascade",
                    detail=self.session.engine,
                    children=self.engine_rows,
                ),
                dict(
                    label="翻译方向",
                    kind="cascade",
                    detail=OPTIONS[self.session.direction][0],
                    children=self.language_rows,
                ),
                dict(
                    label="显示模式",
                    kind="cascade",
                    detail=self.session.view_mode,
                    children=self.view_rows,
                ),
                dict(
                    label="原位无感模式",
                    kind="check",
                    detail="自动收起浮条",
                    selected=self.immersive,
                    command=lambda: self.toggle_option(settings.IMMERSIVE),
                ),
                dict(
                    label="框选后锁定滚动",
                    kind="check",
                    selected=self.scroll_enabled,
                    command=lambda: self.toggle_option(settings.LOCK_SCROLL),
                    detail="本次未锁定"
                    if self.scroll_enabled
                    and self.session.phase == "run"
                    and not self.scroll_lock.active
                    and self.policy.wheel
                    else "",
                ),
                dict(
                    label="截图时保留翻译",
                    kind="check",
                    selected=self.capture_choice.get(),
                    command=self.toggle_capture,
                ),
                sound_row(self.bar),
                language_row(self.bar),
                support_row(self.root),
                dict(kind="separator"),
                dict(
                    label="复制译文",
                    disabled=not self.session.answer,
                    command=lambda: (
                        self.copy_text(self.session.answer) if self.session.answer else None
                    ),
                ),
                dict(label="最近翻译", command=self.recent),
                dict(
                    label="外观", kind="cascade", detail=self.appearance, children=self.style_rows
                ),
                dict(kind="separator"),
                dict(
                    label="结束本次",
                    shortcut="Esc",
                    command=self.stop,
                    disabled=self.session.phase != "run",
                ),
                dict(label="退出墨翎", kind="danger", command=self.root.quit),
            ]
        )
        return rows

    def open_options(self, event: tk.Event) -> str:
        return self.menu.open(self.menu_rows(), self.appearance, event.x_root, event.y_root)

    def toggle(self) -> None:
        self.switch_view(pr.CARD if self.session.view_mode != pr.CARD else pr.REPLACE)

    def view_menu(self) -> None:
        button = self.buttons[1]
        self.menu.open(
            self.view_rows(),
            self.appearance,
            button.winfo_rootx(),
            button.winfo_rooty() + button.winfo_height() + 5,
        )

    def switch_view(self, name: str) -> None:
        self.allow_shade = True
        self.mouse_was_down = True
        if self.policy.persist:
            try:
                pr.save(name)
            except OSError:
                return
        self.session.view_mode = name
        self.session.show = True
        self.session.peeking = False
        if self.session.answer and self.session.layers:
            self.display()
        elif (
            self.session.phase == "run"
            and self.pending_note()
            and (self.session.view_mode != pr.REPLACE or not self.session.busy)
        ):
            self.display()
        elif self.session.phase == "run" and self.session.busy:
            self.wait_view()
        self.paint()

    def choose(self, index: int) -> None:
        """Translate the cached OCR lines again in a new direction."""
        self.session.direction = index
        self.paint()
        if self.session.phase != "run" or not self.session.cached:
            return
        if not self.current_translation():
            self.stop()
            return
        self.invalidate()
        self.session.busy = True
        self.session.answer = ""
        self.session.show = True
        self.session.started = time.perf_counter()
        self.session.compact = False
        self.session.layers = None
        self.card.withdraw()
        self.wait_view()
        self.workers.submit(
            self.session.epoch, *self.session.cached, self.session.direction, self.session.engine
        )
        self.paint("翻译中…")
        if self.session.view_mode == pr.DUAL and self.pending_note():
            self.display()

    def language_menu(self) -> None:
        self.menu.open(
            self.language_rows(),
            self.appearance,
            self.bar.winfo_rootx() + 45,
            self.bar.winfo_rooty() + self.bar.winfo_height() + 5,
        )

    def swap(self) -> None:
        i = {1: 2, 2: 1, 3: 4, 4: 3}.get(self.session.direction)
        if not i:
            i = 1 if re.search("[一-鿿]", self.session.original) else 2
        self.choose(i)
