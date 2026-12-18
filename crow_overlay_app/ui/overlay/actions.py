"""Build translation menus on demand and route commands to the coordinator."""

import tkinter as tk
from typing import Protocol

from crow_overlay_app.config import settings, view_modes
from crow_overlay_app.config.language import ui
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import offline
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.translate.workers import OPTIONS, WorkerPool
from crow_overlay_app.ui.core.menu import Menu
from crow_overlay_app.ui.core.preferences import language_row, sound_row
from crow_overlay_app.ui.core.theme import THEMES
from crow_overlay_app.ui.dialogs.updater import support_row
from crow_overlay_app.ui.host import AppHost
from crow_overlay_app.ui.overlay.card import ResultCardView
from crow_overlay_app.ui.overlay.policy import OverlayPolicy
from crow_overlay_app.ui.overlay.surface import OverlaySurface
from crow_overlay_app.ui.overlay.toolbar import ToolbarView

_SCROLL_LABELS = {
    settings.SCROLL_DISMISS: "结束翻译并滚动",
    settings.SCROLL_LOCK: "锁定滚动",
    settings.SCROLL_ALLOW: "允许滚动",
}


class MenuActions(Protocol):
    @property
    def appearance(self) -> str: ...
    @property
    def code_ready(self) -> bool: ...
    def change_engine(self, name: str) -> None: ...
    def open_translator(self) -> None: ...
    def switch_view(self, name: str) -> None: ...
    def choose(self, index: int) -> None: ...
    def choose_theme(self, name: str) -> None: ...
    def swap(self) -> None: ...
    def begin(self, mode: bool) -> None: ...
    def open_code(self) -> None: ...
    def pin(self) -> None: ...
    def toggle_immersive(self) -> None: ...
    def set_scroll_mode(self, mode: str) -> None: ...
    def toggle_capture(self) -> None: ...
    def stop(self) -> None: ...


class OverlayMenus:
    """Use canonical row keys and resolve current state when each submenu opens."""

    def __init__(
        self, root: tk.Tk, host: AppHost, session: TranslationSession, workers: WorkerPool,
        policy: OverlayPolicy, toolbar: ToolbarView, surface: OverlaySurface,
        card: ResultCardView, actions: MenuActions,
    ) -> None:
        self.root, self.host, self.session = root, host, session
        self.workers, self.policy, self.actions = workers, policy, actions
        self.toolbar, self.surface, self.card = toolbar, surface, card
        self.menu = Menu(root)

    def visible(self) -> bool:
        return self.menu.visible()

    def close(self) -> None:
        self.menu.close()

    def back(self) -> None:
        self.menu.back()

    def lift(self) -> None:
        if self.visible():
            self.menu.win.lift()

    def engine_popup(self) -> None:
        self.menu.open(self.engine_rows(), self.actions.appearance, *self.card.button_anchor(3))

    def view_menu(self) -> None:
        self.menu.open(self.view_rows(), self.actions.appearance, *self.card.button_anchor(1))

    def engine_rows(self) -> list[dict]:
        available = offline.installed()
        labels = {
            tr.CUSTOM: "自定义翻译器",
            tr.OFFLINE_PACK: "仅本机翻译（中英）" if available else "仅本机翻译（未安装）",
            tr.AUTO: "自动切换",
            "MyMemory": "MyMemory（第三方在线）",
            "仅识别文字": "仅识别文字（离线）",
        }
        profile = self.workers.service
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
                command=lambda n=n: self.actions.change_engine(n),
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
                    command=lambda: self.actions.open_translator(),
                ),
            ]
        )
        if self.session.engine == tr.AUTO:
            enabled = tr.early_fallback_enabled()

            def toggle() -> None:
                try:
                    settings.write_flag(settings.EARLY_MOZHI, not enabled)
                except OSError:
                    self.card.show_tip(ui("无法保存并行加速设置"))

            rows.append(dict(kind="separator"))
            if available:
                local_first = settings.read_flag(settings.OFFLINE_FIRST)

                def prefer_local() -> None:
                    try:
                        settings.write_flag(settings.OFFLINE_FIRST, not local_first)
                    except OSError:
                        self.card.show_tip(ui("无法保存本机优先设置"))
                        return
                    self.actions.change_engine(tr.AUTO)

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
                command=lambda n=n: self.actions.switch_view(n),
            )
            for n in view_modes.MODES
        ]

    def language_rows(self) -> list[dict]:
        rows = [
            dict(
                kind="radio",
                label=option[0],
                icon="swap",
                selected=index == self.session.direction,
                command=lambda index=index: self.actions.choose(index),
            )
            for index, option in enumerate(OPTIONS)
        ]
        if self.session.phase == "run":
            rows.append(dict(kind="separator"))
            rows.append(dict(label="交换翻译方向", icon="swap", command=self.actions.swap))
        return rows

    def style_rows(self) -> list[dict]:
        return [
            dict(
                kind="radio",
                label=n,
                icon="swatch",
                selected=n == self.actions.appearance,
                command=lambda n=n: self.actions.choose_theme(n),
            )
            for n in THEMES
        ]

    def scroll_rows(self) -> list[dict]:
        return [
            dict(
                kind="radio",
                label=_SCROLL_LABELS[mode],
                selected=mode == self.surface.scroll_mode,
                command=lambda mode=mode: self.actions.set_scroll_mode(mode),
            )
            for mode in settings.SCROLL_MODES
        ]

    def menu_rows(self) -> list[dict]:
        rows = [
            dict(label="单次翻译", icon="single", shortcut="Alt + X",
                 command=lambda: self.actions.begin(False)),
            dict(label="实时翻译", icon="live", shortcut="Alt + Shift + X",
                 command=lambda: self.actions.begin(True)),
        ]
        if self.actions.code_ready:
            rows.append(dict(label="代码解读", icon="code", command=self.actions.open_code))
        if self.session.phase == "run":
            rows.append(
                dict(label="固定位置", icon="pin", kind="check",
                     selected=self.session.locked, command=self.actions.pin)
            )
        rows.extend(
            [
                dict(kind="separator"),
                dict(
                    label="翻译引擎", icon="engine",
                    kind="cascade",
                    detail=self.session.engine,
                    children=self.engine_rows,
                ),
                dict(
                    label="翻译方向", icon="swap",
                    kind="cascade",
                    detail=OPTIONS[self.session.direction][0],
                    children=self.language_rows,
                ),
                dict(
                    label="显示模式", icon="display",
                    kind="cascade",
                    detail=self.session.view_mode,
                    children=self.view_rows,
                ),
                dict(
                    label="原位无感模式", icon="eye",
                    kind="check",
                    detail="自动收起浮条",
                    selected=self.toolbar.immersive,
                    command=self.actions.toggle_immersive,
                ),
                dict(
                    label="框选后滚动", icon="scroll",
                    kind="cascade",
                    children=self.scroll_rows,
                    detail="本次未锁定"
                    if self.surface.scroll_mode == settings.SCROLL_LOCK
                    and self.session.phase == "run"
                    and not self.surface.scroll_active
                    and self.policy.wheel
                    else _SCROLL_LABELS[self.surface.scroll_mode],
                ),
                dict(
                    label="截图时保留翻译", icon="capture",
                    kind="check",
                    selected=self.surface.capture_enabled,
                    command=self.actions.toggle_capture,
                ),
                sound_row(self.toolbar.window),
                language_row(self.toolbar.window),
                support_row(self.host),
                dict(kind="separator"),
                dict(
                    label="复制译文", icon="copy",
                    disabled=not self.session.answer,
                    command=lambda: (
                        self.card.copy_text(self.session.answer) if self.session.answer else None
                    ),
                ),
                dict(label="最近翻译", icon="history", command=self.card.recent),
                dict(
                    label="外观", icon="appearance", kind="cascade",
                    detail=self.actions.appearance, children=self.style_rows
                ),
                dict(kind="separator"),
                dict(
                    label="结束本次", icon="close",
                    shortcut="Esc",
                    command=self.actions.stop,
                    disabled=self.session.phase != "run",
                ),
                dict(label="退出墨翎", icon="quit", kind="danger", command=self.root.quit),
            ]
        )
        return rows

    def open_options(self, event: tk.Event) -> str:
        return self.menu.open(self.menu_rows(), self.actions.appearance, event.x_root, event.y_root)

    def language_menu(self) -> None:
        self.menu.open(
            self.language_rows(),
            self.actions.appearance,
            self.toolbar.window.winfo_rootx() + 45,
            self.toolbar.window.winfo_rooty() + self.toolbar.window.winfo_height() + 5,
        )
