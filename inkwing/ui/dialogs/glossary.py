"""Local glossary management. Commit explicit edits on Tk's thread before notifying workers."""

import os
import tkinter as tk
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from inkwing.config.language import ui
from inkwing.platform import win32
from inkwing.translate import glossary
from inkwing.ui.core.controls import Button, Segmented
from inkwing.ui.core.forms import InsetForm
from inkwing.ui.core.theme import dpi_scale, tk_font, tokens

_COMMUNITY = "https://github.com/Gary-KU/Inkwing/tree/main/packaging/glossaries"


def _name(pack: glossary.Pack) -> str:
    """Only built-in names are translation keys. Distinguish user packs by ID."""
    return ui(pack.name) if pack.builtin else f"{pack.key[-5:]} · {pack.name}"


class GlossaryDialog(InsetForm):
    """One compact window for pack switches, term lists and an unsaved editor."""

    def __init__(
        self, root: tk.Misc, theme_name: str, state: glossary.State, *,
        on_apply: Callable[[glossary.State], None], on_close: Callable[[], None],
        source: str = "", target: str = "", keep: bool = False,
    ) -> None:
        self.state, self.on_apply, self.on_close = state, on_apply, on_close
        self.theme = t = tokens(theme_name)
        self.win = win = tk.Toplevel(root, class_="InkwingGlossary")
        win.withdraw()
        self.scale = dpi_scale(root)
        left, top, right, bottom = win32.work_area(*root.winfo_pointerxy())
        width = min(462, int((right - left) / self.scale) - 32)
        height = min(416, int((bottom - top) / self.scale) - 48)
        self.short = height < 372
        self.gap = self.px(6 if self.short else 10)
        self.body_width = width - 32
        self.setup_style()
        win.title(ui("术语扩展") + "  ·  Inkwing")
        win.resizable(False, False)
        win.configure(bg=t.bg, padx=self.px(16), pady=self.gap)
        win.geometry(
            f"{self.px(width)}x{self.px(height)}"
            f"+{left + (right - left - self.px(width + 16)) // 2}"
            f"+{top + (bottom - top - self.px(height + 36)) // 2}"
        )
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.close())
        self.page = tk.Frame(win, bg=t.bg)
        self.page.pack(fill="both", expand=True)
        self.editing: glossary.Term | None = None
        self.pack: glossary.Pack | None = None
        if source or target:
            self.edit(glossary.Term(source, None if keep else target))
        else:
            self.library()
        win32.titlebar(win, t.dark, t.bg, transient=True)
        self.present()

    def present(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        if self.editing is not None:
            self.first.focus_set()

    def close(self) -> None:
        if self.win.winfo_exists():
            self.win.destroy()
            self.on_close()

    def _begin(self, title: str, *, tabs: bool = False) -> None:
        """Replace the content, retaining the window's position and dimensions."""
        t = self.theme
        for child in self.page.winfo_children():
            child.destroy()
        self.editing = None
        self.switches: dict[str, Button] = {}
        if not self.short or not tabs:
            head = self.header(self.page, "language", title)
            head.pack(fill="x", pady=(0, self.gap))
        if tabs:
            labels = (ui("领域词库"), ui("个人词典"))
            self.tabs = Segmented(
                self.page, labels, labels[int(self.personal)],
                lambda label: self.library(label == labels[1]), t, width=self.body_width,
            )
            self.tabs.pack(pady=(0, self.gap))
        self.footer = tk.Frame(self.page, bg=t.bg)
        self.footer.pack(side="bottom", fill="x", pady=(self.gap, 0))

    def _ask(self, text: str) -> bool:
        return messagebox.askyesno(ui("术语扩展"), text, parent=self.win, default="no")

    def _warn(self, text: str) -> None:
        messagebox.showwarning(ui("术语扩展"), text, parent=self.win)

    def _commit(self, state: glossary.State) -> bool:
        try:
            glossary.save(state)
        except (OSError, ValueError):
            self._warn(ui("无法保存更改。请检查词条、数量和文件权限。"))
            return False
        self.state = state
        self.on_apply(state)
        return True

    def library(self, personal: bool = False) -> None:
        self.personal, self.pack = personal, None
        self._begin(ui("术语扩展"), tabs=True)
        if personal:
            self._terms(self.state.personal)
            return
        self.button(
            self.footer, ui("社区词库 ↗"), self.community, accent=True
        ).pack(side="left")
        self.button(
            self.footer, ui("导入词库…"), self.import_file, primary=True
        ).pack(side="right")
        t = self.theme
        listing = self._list()
        listing.configure(cursor="hand2")
        for index, pack in enumerate(self.state.packs):
            row = tk.Frame(listing, bg=t.paper, height=self.px(35))
            row.pack_propagate(False)
            arrow = self.button(row, "", lambda p=pack: self.inspect(p))
            arrow.configure(icon="next", fg=t.mute)
            arrow.pack(side="right")
            switch = self.button(row, "", lambda p=pack: self.toggle(p))
            self.switches[pack.key] = switch
            switch.configure(switch=pack.key in self.state.enabled)
            switch.pack(side="right")
            count = self.label(row, ui("{0} 个词条", len(pack.terms)), t.type.caption, t.mute)
            count.pack(side="right", padx=self.px(6))
            label = self.label(row, _name(pack), t.type.body, t.ink)
            label.pack(side="left", fill="both", expand=True, padx=self.px(6))
            for widget in (label, count):
                widget.bind("<Button-1>", lambda _, p=pack: self.inspect(p))
            for widget in (row, label, count, arrow, switch):
                widget.bind("<MouseWheel>", self._scroll)
            if index:
                tk.Frame(row, bg=t.line, height=1).place(x=self.px(6), y=0, relwidth=1)
                listing.insert("end", "\n")
            listing.window_create("end", window=row)
        listing.configure(state="disabled")
        listing.bind("<Configure>", self._resize_rows)

    def _resize_rows(self, event: tk.Event) -> None:
        for widget in event.widget.winfo_children():
            widget.configure(width=max(1, event.width - 2))

    def _scroll(self, event: tk.Event) -> str:
        self.listing.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _list(self) -> tk.Text:
        t = self.theme
        card = self.group(self.page, padding=8, fill="both", expand=True)
        self.listing = tk.Text(
            card, width=1, height=1, font=self.text_font(t.type.body), bg=t.paper, fg=t.ink,
            highlightthickness=0, bd=0, padx=0, pady=0, wrap="none", takefocus=True,
            exportselection=False,
        )
        bar = ttk.Scrollbar(card, orient="vertical", command=self.listing.yview)

        def scroll(first: str, last: str) -> None:
            bar.set(first, last)
            if float(first) > 0 or float(last) < 1:
                if not bar.winfo_manager():
                    bar.pack(side="right", fill="y")
            elif bar.winfo_manager():
                bar.pack_forget()

        self.listing.configure(yscrollcommand=scroll)
        self.listing.pack(side="left", fill="both", expand=True)
        return self.listing

    def inspect(self, pack: glossary.Pack) -> None:
        self.pack = pack
        title = _name(pack)
        face = tk_font(20, True, scale=self.scale)
        while len(title) > 1 and self.win.tk.call("font", "measure", face, title) > self.px(self.body_width - 56):
            title = title[:-2] + "…"
        self._begin(title)
        self._terms(pack.terms)

    def _terms(self, entries: tuple[glossary.Term, ...]) -> None:
        t = self.theme
        footer = self.footer
        if self.pack:
            self.button(footer, ui("返回词库"), self.library).pack(side="left")
            if not self.pack.builtin:
                remove = self.button(footer, ui("移除词库"), self.remove_pack)
                remove.configure(fg=t.danger)
                remove.pack(side="left")
        else:
            self.button(
                footer, ui("添加词条"), lambda: self.edit(glossary.Term("", "")), primary=True
            ).pack(side="right")
        if not entries:
            blank = self.group(self.page, fill="both", expand=True)
            self.label(blank, ui("尚未添加个人词条"), t.type.body, t.mute).pack(expand=True)
            return
        listing = self._list()
        listing.configure(
            wrap="char", cursor="hand2", spacing1=self.px(7), spacing3=self.px(7), padx=self.px(4),
        )
        listing.tag_configure("value", foreground=t.accent)
        listing.tag_configure("scope", foreground=t.mute, font=self.text_font(t.type.caption))
        listing.tag_configure("active", background=t.hint)
        domains = {pack.key: _name(pack) for pack in self.state.packs}
        for i, term in enumerate(entries):
            if i:
                listing.insert("end", "\n")
            listing.insert("end", term.source + "   →   ", ())
            listing.insert("end", term.target or ui("保留原文"), "value")
            if not self.pack and term.domain:
                listing.insert("end", "    ·    " + domains[term.domain], "scope")
        listing.configure(state="disabled")

        def select(index: int) -> str:
            self.selected = max(0, min(len(entries) - 1, index))
            start = f"{self.selected + 1}.0"
            listing.tag_remove("active", "1.0", "end")
            listing.tag_add("active", start, f"{self.selected + 2}.0")
            listing.see(start)
            return "break"

        def activate() -> None:
            self.edit(entries[self.selected], existing=self.pack is None)

        def choose(event: tk.Event) -> str:
            listing.focus_set()
            return select(int(listing.index(f"@0,{event.y}").split(".")[0]) - 1)

        select(0)
        listing.bind("<Button-1>", choose)
        listing.bind("<Double-Button-1>", lambda _: activate())
        listing.bind("<Return>", lambda _: activate())
        for key, delta in (("Up", -1), ("Down", 1)):
            listing.bind(f"<{key}>", lambda _, step=delta: select(self.selected + step))
        self.button(
            footer, ui("指定译法…") if self.pack else ui("编辑词条"), activate, accent=True
        ).pack(side="right")
        self.button(footer, ui("导出…"), self.export_file).pack(side="left")

    def toggle(self, pack: glossary.Pack) -> None:
        enabled = self.state.enabled ^ {pack.key}
        if self._commit(replace(self.state, enabled=enabled)):
            self.switches[pack.key].configure(switch=pack.key in enabled)

    def edit(self, term: glossary.Term, *, existing: bool = False) -> None:
        """Keep drafts in child variables until the user explicitly saves."""
        t = self.theme
        self._begin(ui("编辑词条") if existing else ui("添加词条"))
        self.editing = term
        self.original = term if existing else None
        self.source = tk.StringVar(self.win, value=term.source)
        self.target = tk.StringVar(self.win, value=term.target or "")
        self.form = self.group(self.page, padding=8)
        self.rows = []
        first = self.entry(ui("原文"), self.source)
        self.first = first.winfo_children()[-1].winfo_children()[0]
        _, mode_area = self.row(ui("译文"))
        options = (ui("指定译法"), ui("保留原文"))
        self.mode = Segmented(
            mode_area, options, options[int(term.target is None)], lambda _: self._show_mode(),
            t, width=self.body_width - t.size.form_label - 44,
        )
        self.mode.pack(expand=True)
        self.target_row = self.entry(ui("指定译法"), self.target)
        _, combo_area = self.row(ui("适用范围"))
        self.domains = ["", *(pack.key for pack in self.state.packs)]
        self.scope = ttk.Combobox(
            combo_area, state="readonly", style="Model.TCombobox", width=1,
            font=self.text_font(t.type.small), height=8,
            values=[ui("所有领域"), *map(_name, self.state.packs)],
        )
        self.scope.pack(fill="x", expand=True)
        self.scope.current(self.domains.index(term.domain))
        self.scope.bind("<<ComboboxSelected>>", lambda _: self._show_mode())
        if self.short:
            for row in self.rows:
                row.configure(height=self.px(36))
        self.hint = self.label(self.page, "", t.type.caption, t.mute)
        self.hint.configure(wraplength=self.px(self.body_width - 8))
        self.hint.pack(fill="x", padx=self.px(4), pady=(self.gap, 0))
        self._show_mode()
        self.button(self.footer, ui("保存词条"), self.save_term, primary=True, width=84).pack(side="right")
        self.button(self.footer, ui("取消"), self.cancel).pack(side="right", padx=self.px(6))
        if existing:
            remove = self.button(self.footer, ui("删除词条"), self.delete_term)
            remove.configure(fg=t.danger, hover=t.danger_bg)
            remove.pack(side="left")
        self.first.focus_set()

    def _show_mode(self) -> None:
        self.show_rows([row for row in self.rows if row != self.target_row or self.mode.index == 0])
        self.hint.configure(text=ui("指定词库开启后生效。") if self.scope.current()
                            else ui("个人词条优先于词库，下次翻译生效。"))

    def cancel(self) -> None:
        if self.pack:
            self.inspect(self.pack)
        else:
            self.library(True)

    def save_term(self) -> None:
        try:
            source = self.source.get()
            target = self.target.get() if self.mode.index == 0 else None
            term = glossary.validate_term(glossary.Term(source, target, self.domains[self.scope.current()]))
        except ValueError:
            self._warn(ui("请填写有效的单行词条。原文最多 100 字，译文最多 160 字。"))
            return
        rest = tuple(item for item in self.state.personal if item != self.original)
        key = glossary.key_for(term.source)
        retained = tuple(t for t in rest if t.domain != term.domain or glossary.key_for(t.source) != key)
        if len(rest) != len(retained) and not self._ask(ui("此范围内已有同名词条，替换原来的设置？")):
            return
        if self._commit(replace(self.state, personal=(term, *retained))):
            self.library(True)

    def delete_term(self) -> None:
        if self.original and self._ask(ui("从个人词典删除「{0}」？", self.original.source)):
            rest = tuple(item for item in self.state.personal if item != self.original)
            if self._commit(replace(self.state, personal=rest)):
                self.library(True)

    def remove_pack(self) -> None:
        pack = self.pack
        if not pack or pack.builtin:
            return
        if any(t.domain == pack.key for t in self.state.personal):
            self._warn(ui("请先将关联的个人词条改为其他适用范围。"))
            return
        if self._ask(ui("移除「{0}」？原始文件将保留。", pack.name)):
            packs = tuple(p for p in self.state.packs if p.key != pack.key)
            if self._commit(replace(self.state, packs=packs, enabled=self.state.enabled - {pack.key})):
                self.library()

    def import_file(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self.win, filetypes=[(ui("词库文件"), ("*.json", "*.csv", "*.tsv"))],
        )
        if not filename:
            return
        try:
            state = glossary.import_pack(self.state, Path(filename))
        except (OSError, ValueError):
            self._warn(ui("无法导入。请检查 JSON、CSV 或 TSV 格式、文件大小和词条是否重复。"))
            return
        pack = state.packs[-1]
        if self._ask(ui("导入并启用「{0}」中的 {1} 个词条？", pack.name, len(pack.terms))):
            if self._commit(state):
                self.inspect(pack)
                messagebox.showinfo(ui("术语扩展"), ui("词库已启用，下次翻译生效。"), parent=self.win)

    def export_file(self) -> None:
        if not self.pack and not self._ask(ui(
            "导出个人词典的全部 {0} 个词条？共享前请移除敏感信息。导出的词条不保留领域限制。",
            len(self.state.personal),
        )):
            return
        filename = filedialog.asksaveasfilename(
            parent=self.win, defaultextension=".json", filetypes=[(ui("词库文件"), "*.json")]
        )
        if not filename:
            return
        try:
            glossary.export_terms(self.state, Path(filename), self.pack.key if self.pack else "")
        except (OSError, ValueError):
            self._warn(ui("导出失败。请检查文件权限或同一原文的不同译法。"))
            return
        messagebox.showinfo(ui("术语扩展"), ui("已导出词库。"), parent=self.win)

    def community(self) -> None:
        try:
            os.startfile(_COMMUNITY)
        except OSError:
            self._warn(ui("请在浏览器打开 {0}", _COMMUNITY))
