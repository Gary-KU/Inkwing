"""Reusable keyboard-accessible Tk controls with supersampled Pillow artwork."""

import tkinter as tk
from collections.abc import Callable, Sequence
from typing import Any

from PIL import Image, ImageDraw, ImageTk

from crow_overlay_app.config.language import current, ui
from crow_overlay_app.ui.core.drawing import (
    AA,
    draw_icon,
    draw_segmented,
    draw_toggle,
    rounded,
)
from crow_overlay_app.ui.core.theme import (
    THEMES,
    WHITE,
    ThemeTokens,
    dpi_scale,
    font,
    px,
    tokens,
)


def _theme(value: ThemeTokens | str) -> ThemeTokens:
    return value if isinstance(value, ThemeTokens) else tokens(value)


def _paint_label(label: tk.Label, artwork: Image.Image) -> None:
    size = artwork.width // AA, artwork.height // AA
    label.photo = ImageTk.PhotoImage(
        artwork.resize(size, Image.Resampling.LANCZOS), master=label
    )
    tk.Label.configure(label, image=label.photo)


class _Surface(tk.Frame):
    """A lightweight rounded frame with replaceable corner images and four strips."""

    def __init__(self, master: tk.Misc, radius: int) -> None:
        super().__init__(master, bd=0, highlightthickness=0)
        self.radius = max(1, px(radius, dpi_scale(master)))
        self.inset = int(self.radius * 0.35) + 1
        self.content = tk.Frame(self, bd=0, highlightthickness=0)
        self.content.pack(fill="both", expand=True, padx=self.inset, pady=self.inset)
        self.corners = []
        self.edges = []
        for x in (0, 1):
            for y in (0, 1):
                label = tk.Label(self, bd=0, highlightthickness=0)
                label.place(relx=x, rely=y, anchor=("s" if y else "n") + ("e" if x else "w"))
                self.corners.append((label, x, y))
        for horizontal in (True, False):
            for edge in (0, 1):
                strip = tk.Frame(self)
                if horizontal:
                    strip.place(
                        x=self.radius,
                        rely=edge,
                        relwidth=1,
                        width=-2 * self.radius,
                        height=self.inset,
                        anchor="sw" if edge else "nw",
                    )
                    line = tk.Frame(strip, height=1)
                    line.pack(side="bottom" if edge else "top", fill="x")
                else:
                    strip.place(
                        relx=edge,
                        y=self.radius,
                        relheight=1,
                        height=-2 * self.radius,
                        width=self.inset,
                        anchor="ne" if edge else "nw",
                    )
                    line = tk.Frame(strip, width=1)
                    line.pack(side="right" if edge else "left", fill="y")
                self.edges.append((strip, line, horizontal and not edge))
        self.content.lift()

    def recolor(self, color: str, border: str | None, specular: str | None) -> None:
        background = self.master["bg"]
        self.configure(bg=background)
        self.content.configure(bg=color)
        unit = self.radius * AA
        image = Image.new("RGB", (unit * 2, unit * 2), background)
        draw = ImageDraw.Draw(image)
        rounded(draw, (0, 0, unit * 2 - 1, unit * 2 - 1), unit, color, border, AA)
        if specular:
            draw.arc((0, 0, unit * 2 - 1, unit * 2 - 1), 230, 310, fill=specular, width=AA)
        for label, x, y in self.corners:
            _paint_label(
                label, image.crop((x * unit, y * unit, (x + 1) * unit, (y + 1) * unit))
            )
        for strip, line, top in self.edges:
            strip.configure(bg=color)
            line.configure(bg=specular if top and specular else border or color)


def surface(
    master: tk.Misc,
    color: str,
    radius: int = 16,
    border: str | None = None,
    specular: str | None = None,
    **pack: Any,
) -> tk.Frame:
    """Create a rounded frame with a logical radius and standard Tk pack options."""
    outer = _Surface(master, radius)
    outer.pack(**pack)
    outer.recolor(color, border, specular)
    return outer.content


def retint(
    frame: tk.Frame, color: str, border: str | None = None, specular: str | None = None
) -> None:
    """Repaint a surface without recreating its contents or changing focus."""
    frame.master.recolor(color, border, specular)


class Button(tk.Label):
    """An icon, text, toggle or combination, sized in logical pixels."""

    def __init__(
        self,
        master: tk.Misc,
        text: str,
        command: Callable[[], object],
        *,
        color: str,
        ink: str,
        hover: str,
        dim: str,
        icon: str | None = None,
        height: int = 34,
        pad: int = 14,
        size: int = 14,
        bold: bool = False,
        radius: int = 10,
        min_width: int = 0,
        theme: ThemeTokens | str = THEMES[0],
        icon_only: bool = False,
    ) -> None:
        super().__init__(
            master,
            bd=0,
            highlightthickness=0,
            bg=master["bg"],
            takefocus=1,
            cursor="hand2",
            padx=0,
            pady=0,
        )
        self.command, self.title = command, text
        self.color, self.ink, self.hover, self.dim = color, ink, hover, dim
        self.icon, self.height, self.pad, self.radius = icon, height, pad, radius
        self.icon_only = icon_only
        self.scale, self.theme = dpi_scale(master), _theme(theme)
        self.face = font(px(size, self.scale * AA), bold)
        self.min_width = min_width
        self.over = self.down = self.focused = self.disabled = False
        self.switch = None
        self.switch_position = None
        for sequence, key, value in (
            ("<Enter>", "over", True),
            ("<Leave>", "over", False),
            ("<ButtonPress-1>", "down", True),
            ("<FocusIn>", "focused", True),
            ("<FocusOut>", "focused", False),
        ):
            self.bind(
                sequence, lambda _, attribute=key, flag=value: self.change(attribute, flag)
            )
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)
        self.paint()

    def change(self, key: str, value: bool) -> None:
        setattr(self, key, value)
        self.paint()

    def release(self, event: tk.Event) -> None:
        """Invoke only for a press and release within the button."""
        pressed = self.down
        self.change("down", False)
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self, event: tk.Event | None = None) -> str:
        """Run the command when enabled and consume the Tk activation event."""
        if not self.disabled:
            self.command()
        return "break"

    def _paint_state(self) -> tuple[object, ...]:
        """Include the parent color because the rounded corners expose it."""
        return (
            self.master["bg"],
            self.theme,
            self.scale,
            self.face,
            self.title,
            self.icon,
            self.icon_only,
            self.switch,
            self.switch_position,
            self.color,
            self.ink,
            self.hover,
            self.dim,
            self.height,
            self.pad,
            self.radius,
            self.min_width,
            self.disabled,
            self.focused,
            self.over,
            self.down,
        )

    def configure(self, **kwargs: Any) -> None:
        """Forward native Tk options while reusing unchanged Pillow artwork."""
        if "theme" in kwargs:
            self.theme = _theme(kwargs.pop("theme"))
        for key, target in (
            ("text", "title"),
            ("fg", "ink"),
            ("bg", "color"),
            ("icon", "icon"),
            ("hover", "hover"),
            ("switch", "switch"),
            ("switch_position", "switch_position"),
            ("dim", "dim"),
        ):
            if key in kwargs:
                setattr(self, target, kwargs.pop(key))
        if "state" in kwargs:
            self.disabled = kwargs.pop("state") == "disabled"
            cursor = "arrow" if self.disabled else "hand2"
            focus = int(not self.disabled)
            if "cursor" in kwargs or self.cget("cursor") != cursor:
                kwargs["cursor"] = cursor
            if "takefocus" in kwargs or str(self.cget("takefocus")) != str(focus):
                kwargs["takefocus"] = focus
        if kwargs:
            super().configure(**kwargs)
        if self._paint_state() == self._painted:
            return
        self.paint()

    def paint(self) -> None:
        """Render at the current scale and downsample to the target pixel size."""
        style_tokens = self.theme
        fg = self.dim if self.disabled else self.ink
        background = self.master["bg"]
        caption = "" if self.icon_only else self.title
        color = self.hover if self.over and not self.disabled else self.color
        unit = self.scale * AA
        icon_size = style_tokens.size.icon * unit
        gap = style_tokens.space.sm * unit
        width = self.face.getlength(caption)
        if self.icon:
            width += icon_size + (gap if caption else 0)
        if self.switch is not None:
            width += unit * style_tokens.size.toggle_width + (
                gap if caption or self.icon else 0
            )
        image_width = (
            max(1, round((width + self.pad * 2 * unit) / AA), px(self.min_width, self.scale))
            * AA
        )
        image_height = px(self.height, self.scale) * AA
        image = Image.new("RGB", (image_width, image_height), background)
        draw = ImageDraw.Draw(image)
        rounded(
            draw,
            (1, 1, image_width - 2, image_height - 2),
            self.radius * unit,
            color or background,
            self.ink if self.focused else None,
            unit,
        )
        x = (image_width - width) / 2
        center_y = image_height / 2 + (unit if self.down else 0)
        if self.icon:
            draw_icon(draw, self.icon, x, center_y - icon_size / 2, fg, size=icon_size)
            x += icon_size + gap
        if caption:
            draw.text((x, center_y - unit), caption, fill=fg, font=self.face, anchor="lm")
            x += self.face.getlength(caption) + gap
        if self.switch is not None:
            draw_toggle(
                draw,
                x,
                center_y - style_tokens.size.toggle_height * unit / 2,
                self.switch,
                style_tokens,
                scale=unit,
                position=self.switch_position,
            )
        _paint_label(self, image)
        self._painted = self._paint_state()


class Segmented(tk.Label):
    """Single-choice control with a raised thumb, keyboard navigation and live recoloring."""

    def __init__(
        self,
        parent: tk.Misc,
        values: Sequence[str],
        selected: str,
        command: Callable[[str], object],
        theme: ThemeTokens | str,
        *,
        width: int = 320,
        height: int = 32,
    ) -> None:
        super().__init__(
            parent,
            bd=0,
            highlightthickness=0,
            bg=parent["bg"],
            takefocus=1,
            cursor="hand2",
            padx=0,
            pady=0,
        )
        self.scale = dpi_scale(parent)
        self.width, self.height = px(width, self.scale), px(height, self.scale)
        self.command, self.theme = command, _theme(theme)
        self.focused = self.disabled = False
        self.hover = -1
        self.set_values(values, selected)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", lambda event: self._hover(self._hit(event.x)))
        self.bind("<Leave>", lambda _: self._hover(-1))
        self.bind("<FocusIn>", lambda _: self._focus(True))
        self.bind("<FocusOut>", lambda _: self._focus(False))
        for key, step in (("Left", -1), ("Right", 1), ("Up", -1), ("Down", 1)):
            self.bind(f"<{key}>", lambda _, delta=step: self._move(delta))

    def set_theme(self, theme: ThemeTokens | str) -> None:
        """Recolor the control while preserving selection and keyboard focus."""
        self.theme = _theme(theme)
        super().configure(bg=self.master["bg"])
        self.paint()

    def set_values(self, values: Sequence[str], selected: str) -> None:
        """Choose the first segment if the old selection is no longer available."""
        if not values:
            raise ValueError("Segmented controls require at least one option.")
        self.values = tuple(values)
        self.set(selected if selected in self.values else self.values[0])

    def set(self, value: str) -> None:
        """Set the visible segment without dispatching a user action."""
        self.index = self.values.index(value)
        self.paint()

    def get(self) -> str:
        return self.values[self.index]

    def current(self, index: int | None = None) -> int | None:
        """Read the selected index or select a segment by its position."""
        if index is None:
            return self.index
        self.set(self.values[index])

    def configure(self, **kwargs: Any) -> None:
        """Apply style or state changes without replacing the widget."""
        if "state" in kwargs:
            self.disabled = kwargs.pop("state") == "disabled"
            kwargs.update(
                cursor="arrow" if self.disabled else "hand2", takefocus=not self.disabled
            )
        if kwargs:
            super().configure(**kwargs)
        self.paint()

    def _hover(self, index: int) -> None:
        if index != self.hover:
            self.hover = index
            self.paint()

    def _focus(self, focused: bool) -> None:
        self.focused = focused
        self.paint()

    def _hit(self, x: int) -> int:
        return next(
            (
                index
                for index, (left, _, right, _) in enumerate(self.boxes)
                if left <= x * AA < right
            ),
            -1,
        )

    def _click(self, event: tk.Event) -> None:
        if not self.disabled:
            self.focus_set()
            self._select(self._hit(event.x))

    def _move(self, step: int) -> str:
        if not self.disabled:
            self._select((self.index + step) % len(self.values))
        return "break"

    def _select(self, index: int) -> None:
        if index >= 0 and index != self.index:
            self.current(index)
            self.command(self.get())

    def paint(self) -> None:
        """Render at the current scale and downsample to the target pixel size."""
        style_tokens, unit = self.theme, self.scale * AA
        image_width, image_height = self.width * AA, self.height * AA
        image = Image.new("RGB", (image_width, image_height), self.master["bg"])
        draw = ImageDraw.Draw(image)
        self.boxes = draw_segmented(
            draw,
            (0, 0, image_width, image_height),
            len(self.values),
            self.index,
            style_tokens,
            scale=unit,
        )
        for index, (label, box) in enumerate(zip(self.values, self.boxes)):
            label = ui("关闭推理") if label == "关闭" and current() != "zh" else ui(label)
            left, top, right, bottom = box
            active = index == self.index
            ink = (
                style_tokens.disabled
                if self.disabled
                else style_tokens.ink
                if active or index == self.hover
                else style_tokens.mute
            )
            for size in range(style_tokens.type.small, 9, -1):
                face = font(px(size, unit), active)
                if face.getlength(label) <= right - left - 8 * unit:
                    break
            draw.text(
                ((left + right) / 2, (top + bottom) / 2 - unit),
                label,
                anchor="mm",
                fill=ink,
                font=face,
            )
        if self.focused:
            rounded(
                draw,
                (0, 0, image_width - 1, image_height - 1),
                style_tokens.radius.tabs * unit,
                outline=style_tokens.accent,
                width=unit,
            )
        _paint_label(self, image)


class Opacity(tk.Canvas):
    """A bounded integer percentage slider with a single drag and paint scale."""

    def __init__(
        self,
        master: tk.Misc,
        value: tk.IntVar,
        update: Callable[[int], None],
        fg: str,
        track: str,
    ) -> None:
        self.scale = dpi_scale(master)
        super().__init__(
            master,
            bg=master["bg"],
            width=px(94, self.scale),
            height=px(28, self.scale),
            bd=0,
            highlightthickness=0,
            takefocus=1,
            cursor="hand2",
        )
        self.value, self.update_alpha, self.fg, self.track = value, update, fg, track
        self.bind("<Button-1>", self.drag)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<Left>", lambda event: self.set(self.value.get() - 1))
        self.bind("<Right>", lambda event: self.set(self.value.get() + 1))
        self.set(value.get())

    def set_theme(self, fg: str, track: str) -> None:
        self.fg, self.track = fg, track
        self.configure(bg=self.master["bg"])
        self.set(self.value.get())

    def drag(self, event: tk.Event) -> None:
        self.set(round(55 + 45 * (event.x / self.scale - 9) / 76))

    def set(self, value: int) -> None:
        """Clamp the percentage and redraw the thumb at the corresponding point."""
        value = min(100, max(55, value))
        self.value.set(value)
        self.update_alpha(value)
        x = 9 + 76 * (value - 55) / 45
        self.delete("all")
        unit = self.scale
        for end, color in ((85, self.track), (x, self.fg)):
            self.create_line(
                9 * unit,
                14 * unit,
                end * unit,
                14 * unit,
                width=4 * unit,
                fill=color,
                capstyle="round",
            )
        self.create_oval(
            (x - 7) * unit,
            7 * unit,
            (x + 7) * unit,
            21 * unit,
            fill=WHITE,
            outline=self.fg,
            width=2 * unit,
        )
