"""Build translation menus on demand and route commands to the coordinator."""

import tkinter as tk
from typing import Protocol

from inkwing.config import settings, view_modes
from inkwing.config.language import ui
from inkwing.translate import custom, engine as tr, offline, refine_pack
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import OPTIONS, WorkerPool
from inkwing.ui.core.menu import Menu
from inkwing.ui.core.preferences import language_row, sound_row
from inkwing.ui.core.theme import THEMES
from inkwing.ui.dialogs.updater import support_row
from inkwing.ui.host import AppHost
from inkwing.ui.overlay.card import ResultCardView
from inkwing.ui.overlay.policy import OverlayPolicy
from inkwing.ui.overlay.surface import OverlaySurface
from inkwing.ui.overlay.toolbar import ToolbarView

# Describe suitability, not a score tied to one text or network.
_ENGINE_CAPABILITIES = {
    tr.AUTO: "多线路切换",
    tr.OFFLINE_PACK: "基础 · 长文较弱",
    tr.GOOGLE: "通用翻译",
    tr.MOZHI: "Google 中转",
    tr.MEMORY: "在线备用 · 长文较弱",
    tr.CUSTOM: "取决于模型",
    tr.OCR_ONLY: "只提取文字",
}

_SCROLL_LABELS = {
    settings.SCROLL_DISMISS: "结束翻译并滚动",
    settings.SCROLL_LOCK: "锁定滚动",
    settings.SCROLL_ALLOW: "滚动并保留结果",
}


class MenuActions(Protocol):
    @property
    def appearance(self) -> str: ...
    @property
    def code_ready(self) -> bool: ...
    def change_engine(self, name: str) -> None: ...
    def refine_current(self) -> None: ...
    def open_translator(self) -> None: ...
    def open_glossary(self, *, source: str = "", target: str = "", keep: bool = False) -> None: ...
    def set_tech_online(self, enabled: bool) -> None: ...
    def set_auto_refine(self, enabled: bool) -> None: ...
    def set_custom_refinement(self, enabled: bool) -> None: ...
    def switch_view(self, name: str) -> None: ...
    def choose(self, index: int) -> None: ...
    def choose_theme(self, name: str) -> None: ...
    def swap(self) -> None: ...
    def begin(self, mode: bool) -> None: ...
    def open_code(self) -> None: ...
    def pin(self) -> None: ...
    def toggle_immersive(self) -> None: ...
    def set_scroll_mode(self, mode: str, *, waiting: bool = False) -> None: ...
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

    def term_menu(self, event: tk.Event, text: str, *, source: bool) -> str:
        """Keep the selected side even if the card changes before the command runs."""
        edit = self.actions.open_glossary
        if source:
            rows = [
                dict(label="保留原文", icon="eye", command=lambda: edit(source=text, keep=True)),
                dict(label="指定译法…", icon="language", command=lambda: edit(source=text)),
            ]
        else:
            rows = [dict(label="加入个人词典…", icon="paste", command=lambda: edit(target=text))]
        return self.menu.open(rows, self.actions.appearance, event.x_root, event.y_root)

    def engine_rows(self) -> list[dict]:
        available = offline.installed()
        profile = self.workers.service
        sources = self.session.automatic_sources
        labels = {
            tr.CUSTOM: profile.kind if profile else tr.CUSTOM,
            tr.OFFLINE_PACK: "仅本机翻译（中英）",
            tr.OCR_ONLY: "仅识别文字（离线）",
        }
        rows = [
            dict(
                kind="radio",
                label=labels.get(n, tr.display_name(n)),
                detail=(
                    " · ".join(map(ui, sources)) if n == tr.AUTO and sources
                    else "自备密钥" if n == tr.CUSTOM and profile and profile.kind in custom.SIGNED_ENDPOINTS
                    else "未安装" if n == tr.OFFLINE_PACK and not available
                    else _ENGINE_CAPABILITIES[n]
                ),
                detail_literal=n == tr.AUTO and bool(sources),
                disabled=n == tr.OFFLINE_PACK and not available,
                selected=n == self.session.engine,
                command=lambda n=n: self.actions.change_engine(n),
            )
            for n in (tr.AUTO, tr.GOOGLE, tr.MOZHI, tr.MEMORY,
                      tr.OFFLINE_PACK, tr.OCR_ONLY, tr.CUSTOM)
            if n != tr.CUSTOM or profile or self.session.engine == tr.CUSTOM
        ]
        rows.insert(4, dict(kind="separator"))
        rows.insert(6, dict(
            label="混元长文精译", icon="spark",
            detail="本次本机精译" if refine_pack.installed() else "下载模型",
            command=self.actions.refine_current,
        ))
        rows.insert(8, dict(kind="separator"))
        rows.append(dict(
            label="接入翻译器…", detail="本地模型 / API", icon="engine",
            command=self.actions.open_translator,
        ))
        if self.session.engine == tr.AUTO:
            rows.append(dict(kind="separator"))
            rows.append(dict(
                label="自动切换选项", icon="settings", kind="cascade",
                detail="混元优先" if settings.read_flag(settings.AUTO_REFINE) else "",
                children=self.automatic_rows,
            ))
        return rows

    def automatic_rows(self) -> list[dict]:
        if self.session.engine != tr.AUTO:
            return []
        available = offline.installed()
        enabled = tr.early_fallback_enabled()
        auto_refine = settings.read_flag(settings.AUTO_REFINE)
        rows = [dict(
            kind="check", label="长文优先本机混元",
            detail="仅单次长文" if refine_pack.installed() else "下载后启用",
            selected=auto_refine, command=lambda: self.actions.set_auto_refine(not auto_refine),
        )]

        profile = self.workers.service
        custom_enabled = bool(profile and profile.kind in custom.LLM_KINDS)
        if custom_enabled:
            opted_in = settings.read_flag(settings.TECH_CUSTOM_FIRST)
            rows.append(dict(
                kind="check", label="科技长文先快后精",
                detail="使用已设模型" if available else "建议安装离线快译包",
                selected=opted_in, command=lambda: self.actions.set_custom_refinement(not opted_in),
            ))

        def toggle() -> None:
            try:
                settings.write_flag(settings.EARLY_MOZHI, not enabled)
            except OSError:
                self.card.show_tip(ui("无法保存并行加速设置"))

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
            tech_online = settings.read_flag(settings.TECH_ONLINE)
            rows.append(dict(
                label="技术长文优先在线", kind="check",
                detail="仅快译" if auto_refine else "失败转本机",
                selected=tech_online, command=lambda: self.actions.set_tech_online(not tech_online),
            ))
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
        if self.session.showing_ocr:
            return [
                dict(kind="radio", label="原文", selected=not self.session.ocr_card,
                     command=lambda: self.actions.switch_view(view_modes.REPLACE)),
                dict(kind="radio", label=view_modes.CARD, selected=self.session.ocr_card,
                     command=lambda: self.actions.switch_view(view_modes.CARD)),
            ]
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
            dict(kind="cascade", label=label, detail=self.scroll_detail(waiting=waiting),
                 children=lambda waiting=waiting: self.scroll_choices(waiting=waiting))
            for label, waiting in (("出结果前", True), ("出结果后", False))
        ]

    def scroll_detail(self, *, waiting: bool) -> str:
        mode = self.surface.wait_scroll_mode if waiting else self.surface.scroll_mode
        if (
            self.session.phase == "run" and waiting != self.session.result_ready
            and mode == settings.SCROLL_LOCK and not self.surface.scroll_active and self.policy.wheel
        ):
            return "本次未锁定"
        return _SCROLL_LABELS[mode]

    def scroll_choices(self, *, waiting: bool) -> list[dict]:
        current = self.surface.wait_scroll_mode if waiting else self.surface.scroll_mode
        return [
            dict(kind="radio", label=_SCROLL_LABELS[mode], selected=mode == current,
                 command=lambda mode=mode: self.actions.set_scroll_mode(mode, waiting=waiting))
            for mode in settings.SCROLL_MODES
        ]

    def start_rows(self) -> list[dict]:
        rows = [
            dict(label="单次翻译", icon="single", shortcut="Alt + X",
                 command=lambda: self.actions.begin(False)),
            dict(label="实时翻译", icon="live", shortcut="Alt + Shift + X",
                 command=lambda: self.actions.begin(True)),
        ]
        if self.actions.code_ready:
            rows.append(dict(label="代码解读", icon="code", command=self.actions.open_code))
        return rows

    def display_mode(self) -> str:
        if self.session.showing_ocr:
            return view_modes.CARD if self.session.ocr_card else "原文"
        return self.session.view_mode

    def display_rows(self) -> list[dict]:
        """Keep view choices and the behavior of a visible result together."""
        rows = [*self.view_rows(), dict(kind="separator")]
        if self.session.phase == "run":
            rows.append(dict(
                label="固定位置", icon="pin", kind="check",
                selected=self.session.locked, command=self.actions.pin,
            ))
        rows.extend([
            dict(
                label="原位无感模式", icon="eye", kind="check", detail="自动收起浮条",
                selected=self.toolbar.immersive, command=self.actions.toggle_immersive,
            ),
            dict(
                label="框选后滚动", icon="scroll", kind="cascade", children=self.scroll_rows,
                detail=self.scroll_detail(waiting=not self.session.result_ready),
            ),
            dict(
                label="截图时保留翻译", icon="capture", kind="check",
                selected=self.surface.capture_enabled, command=self.actions.toggle_capture,
            ),
        ])
        return rows

    def preference_rows(self) -> list[dict]:
        return [
            dict(label="外观", icon="appearance", kind="cascade",
                 detail=self.actions.appearance, children=self.style_rows),
            language_row(self.toolbar.window),
            sound_row(self.toolbar.window),
            dict(kind="separator"),
            dict(label="术语扩展", icon="paste", command=self.actions.open_glossary),
        ]

    def result_commands(self) -> list[dict]:
        return [*self.start_rows(), dict(kind="separator"),
                dict(label="本机长文精译", icon="spark", command=self.actions.refine_current)]

    def engine_summary(self) -> str:
        profile = self.workers.service
        if self.session.engine == tr.CUSTOM and profile:
            return profile.kind
        sources = self.session.automatic_sources
        if not sources:
            return tr.display_name(self.session.engine)
        name = ui(sources[0])
        return f"{name} +{len(sources) - 1}" if len(sources) > 1 else name

    def menu_rows(self) -> list[dict]:
        """Prioritize launching a capture when idle and acting on the result when active."""
        active = self.session.phase == "run"
        if active:
            rows = [
                dict(label="复制原文" if self.session.showing_ocr else "复制译文",
                     icon="copy", disabled=not self.session.answer,
                     command=lambda: self.card.copy_text(self.session.answer)),
                dict(label="翻译与解读", icon="single", kind="cascade", children=self.result_commands),
            ]
        else:
            rows = self.start_rows()
        rows.extend([
            dict(label="最近翻译", icon="history", command=self.card.recent),
            dict(kind="separator"),
            dict(label="翻译引擎", icon="engine", kind="cascade",
                 detail=self.engine_summary(), detail_literal=bool(self.session.automatic_sources),
                 children=self.engine_rows),
            dict(label="翻译方向", icon="swap", kind="cascade",
                 detail=OPTIONS[self.session.direction][0], children=self.language_rows),
            dict(label="显示与交互", icon="display", kind="cascade",
                 detail=self.display_mode(), children=self.display_rows),
            dict(kind="separator"),
            dict(label="偏好设置", icon="settings", kind="cascade",
                 detail=self.actions.appearance, children=self.preference_rows),
            support_row(self.host),
            dict(kind="separator"),
        ])
        if active:
            rows.append(dict(label="结束本次", icon="close", shortcut="Esc", command=self.actions.stop))
        rows.append(dict(label="退出墨翎", icon="quit", kind="danger", command=self.root.quit))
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
