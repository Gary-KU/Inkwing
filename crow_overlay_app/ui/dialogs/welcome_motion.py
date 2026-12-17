"""Interruptible welcome animation. All tracks share one refresh-paced Tk timer."""

import math

from PIL import Image, ImageTk

from crow_overlay_app.ui.core.controls import Button
from crow_overlay_app.ui.core.motion import Motion
from crow_overlay_app.ui.dialogs import welcome_art as art
from crow_overlay_app.ui.dialogs.welcome_view import STEPS, WelcomeView


class WelcomeMotion:
    """Animate only small foreground elements and leave pointer targets stationary."""

    def __init__(self, view: WelcomeView) -> None:
        self.view = view
        self.clock = Motion(view.win)
        self.step = 0
        self.progress = self.press = 0.0
        self.dots: ImageTk.PhotoImage | None = None
        self.last_badge: tuple[int, int] | None = None
        self.dot = view.indicator.create_image(0, 0, anchor="nw")
        self.mark = view.canvas.create_image(0, 0)
        self.badge_side = view.px(min(134, view.hero_height * 0.86))
        # Expensive antialiasing and shadow work stays out of the frame callbacks.
        self.badges = [
            art.mark(view.scale, name).resize(
                (self.badge_side, self.badge_side), Image.Resampling.LANCZOS
            )
            for name in STEPS
        ]
        self.badge = self.badges[0]
        self.turn(0, animate=False)

    def reveal(self) -> None:
        self.clock.play("page", 0.38, self.pose)

    def turn(self, step: int, *, animate: bool) -> None:
        """Snapshot the current pose so reversing a page change never resets the badge."""
        self.direction = (step > self.step) - (step < self.step)
        self.from_step = self.progress
        self.from_press = self.press
        self.from_badge = self.badge
        self.step = step
        if animate:
            self.clock.play("page", 0.32, self.pose)
        else:
            self.pose(1.0)

    def greet(self) -> None:
        def move(progress: float) -> None:
            self.view.heading.place_configure(y=self.view.px(5 * (1 - progress) ** 3))

        self.clock.play("language", 0.16, move)

    def toggle(self, name: str, switch: Button, value: bool) -> None:
        start = switch.switch_position
        if start is None:
            start = float(switch.switch)

        def slide(progress: float) -> None:
            eased = progress * progress * (3 - 2 * progress)
            position = start + (float(value) - start) * eased
            switch.configure(switch=value, switch_position=position if progress < 1 else None)

        self.clock.play(name, 0.145, slide)

    def redraw_indicator(self) -> None:
        view = self.view
        self.dots = ImageTk.PhotoImage(
            art.indicator(view.theme, view.scale, self.progress, len(STEPS)), master=view.indicator
        )
        view.indicator.itemconfigure(self.dot, image=self.dots)

    def pose(self, progress: float) -> None:
        view = self.view
        if self.direction:
            wave = self.from_press * math.cos(7.6 * progress) + 0.15 * math.sin(7.6 * progress)
        else:
            wave = 0.22 * math.cos(6.6 * progress)
        self.press = math.exp(-4.8 * progress) * wave if progress < 1 else 0
        arriving = 1 - min(1, progress * 1.42)
        offset = arriving**3
        view.heading.place_configure(x=view.px(12 * self.direction * offset))
        view.subtitle.place_configure(x=view.px(8 * self.direction * offset))
        position = self.step + (self.from_step - self.step) * offset
        if self.progress != position or self.dots is None:
            self.progress = position
            self.redraw_indicator()

        target = self.badges[self.step]
        self.badge = (
            Image.blend(target, self.from_badge, arriving**2)
            if arriving and self.from_badge is not target
            else target
        )
        side = round(self.badge_side * (1 - self.press))
        if self.last_badge != (side, self.step) or self.badge is not target:
            image = self.badge
            if side != self.badge_side:
                image = image.resize((side, side), Image.Resampling.BILINEAR)
            self.frame = ImageTk.PhotoImage(image, master=view.canvas)
            view.canvas.itemconfigure(self.mark, image=self.frame)
            self.last_badge = (side, self.step) if self.badge is target else None
        view.canvas.coords(
            self.mark, view.px(view.width / 2), view.px(view.hero_height / 2 + 38 * self.press)
        )

    def stop(self) -> None:
        self.clock.stop()
