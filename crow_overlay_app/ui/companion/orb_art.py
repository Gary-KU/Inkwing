"""Companion artwork. Draw the badge separately from its click-through reaction."""

import io
import math
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from crow_overlay_app.config.characters import CHARACTERS, CROW, NAIWA
from crow_overlay_app.paths import ICON
from crow_overlay_app.ui.core.drawing import AA
from crow_overlay_app.ui.core.theme import blend


def load_poses(path: Path) -> tuple[Image.Image, ...]:
    """The local sheet has three aligned cells. Preserve the common baseline."""
    with Image.open(path) as sheet:
        width, height = sheet.size
        if width != 1536 or height != 1024:
            raise ValueError("Expected the local three-pose sprite sheet")
        sheet = sheet.convert("RGBA")
        return tuple(sheet.crop((x, 0, x + 512, height)) for x in (0, 512, 1024))


def pose_at(t: float) -> int:
    """Rest, intake, head back, short forward breaths, and a final settling beat."""
    for end, frame in (
        (0.04, 0), (0.095, 1), (0.26, 2), (0.34, 1), (0.55, 2),
        (0.65, 1), (0.84, 2), (0.93, 1), (1.19, 2), (1.37, 1),
    ):
        if t < end:
            return frame
    return 0


class Laugh:
    """Decode the local alpha animation on demand, synced to the original WAV."""

    @classmethod
    def load(cls, folder: Path, size: int) -> "Laugh | None":
        base = folder / CHARACTERS[NAIWA].laugh
        animation = base.with_suffix(".webp")
        sound = base.with_suffix(".wav")
        try:
            with wave.open(str(sound), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
            if not 0 < duration <= 5 or animation.stat().st_size > 8_000_000:
                return None
            frames = Image.open(io.BytesIO(animation.read_bytes()), formats=("WEBP",))
            if (
                frames.width != frames.height or frames.width > 1024
                or not 2 <= frames.n_frames <= 180 or frames.mode != "RGBA"
            ):
                frames.close()
                return None
            return cls(frames, sound, duration, size)
        except (OSError, ValueError, wave.Error, EOFError, KeyError):
            return None

    def __init__(self, frames, sound, duration, size):
        self.frames, self.sound = frames, sound
        self.duration, self.size = duration, size

    def index(self, progress: float) -> int:
        return min(self.frames.n_frames - 1, int(progress * self.frames.n_frames))

    def frame(self, index: int) -> Image.Image:
        self.frames.seek(index)
        image = self.frames.resize((self.size, self.size), Image.Resampling.LANCZOS)
        # A soft contact shadow separates the cutout from both dark and light apps.
        alpha = image.getchannel("A")
        result = Image.new("RGBA", image.size, "#152235")
        result.putalpha(alpha.filter(ImageFilter.GaussianBlur(self.size * .016)).point(
            lambda v: v // 3
        ))
        result.alpha_composite(image)
        edge = min((index + 1) / 3, (self.frames.n_frames - index) / 5)
        if edge < 1:
            result.putalpha(result.getchannel("A").point(lambda v: round(v * edge)))
        return result


class Artwork:
    @classmethod
    def from_folder(cls, folder: Path, diameter: int) -> "Artwork":
        """Share the desktop sprite source with the welcome preview."""
        return cls(folder / CHARACTERS[NAIWA].sprite, diameter)

    def __init__(self, path: Path, diameter: int):
        self.diameter = diameter
        self.poses = load_poses(path)
        self.size = round(diameter * 2.8)
        with Image.open(ICON) as icon:
            self.crow = icon.convert("RGBA")
        self.sprites = [
            image.resize((self.size // 2, self.size), Image.Resampling.LANCZOS)
            for image in self.poses
        ]
        self.shadows = []
        for sprite in self.sprites:
            pad = self.size // 8
            alpha = Image.new("L", (sprite.width + pad * 2, sprite.height + pad * 2))
            alpha.paste(sprite.getchannel("A"), (pad, pad))
            shadow = Image.new("RGBA", alpha.size, "#152235")
            shadow.putalpha(alpha.filter(ImageFilter.GaussianBlur(self.size * 0.023)).point(
                lambda v: v // 3
            ))
            self.shadows.append(shadow)
        self.frames = {}

    def button(self, skin: str, state: str = "rest", pose: int = 0) -> Image.Image:
        key = skin, state, pose
        if key in self.frames:
            return self.frames[key]
        n = self.diameter * AA
        active = state == "hover"
        ring = "#e8f6ff" if active else "#393c42"
        character = CHARACTERS[skin]
        accent = character.accent
        base = Image.new("RGB", (n, n), ring)
        draw = ImageDraw.Draw(base)
        draw.ellipse((0, 0, n - 1, n - 1), ring, outline="#767b83", width=AA)
        rim = (3 if active else 5 if state == "down" else 4) * AA
        inner = n - 2 * rim
        mask = Image.new("L", (inner, inner))
        ImageDraw.Draw(mask).ellipse((0, 0, inner - 1, inner - 1), fill=255)
        if character.sprite:
            fill = ImageOps.colorize(
                Image.linear_gradient("L").resize(mask.size), "#fff3cc", "#ffb33b"
            )
            # A tighter bust reads clearly at normal desktop scale.
            portrait = self.poses[pose].crop((0, 24, 512, 536))
            portrait = portrait.resize(mask.size, Image.Resampling.LANCZOS)
            fill.paste(portrait, mask=portrait.getchannel("A"))
        else:
            fill = Image.new("RGB", mask.size, accent)
            face = self.crow.resize(mask.size, Image.Resampling.LANCZOS)
            fill.paste(face, mask=face.getchannel("A"))
        base.paste(fill, (rim, rim), mask)
        draw.ellipse(
            (rim, rim, n - rim - 1, n - rim - 1),
            outline=blend(accent, "#ffffff", 0.31), width=AA,
        )
        draw.arc((AA, AA, n - AA, n - AA), 219, 310, fill="#f1f3f6", width=AA // 2)
        if skin == CROW and pose:
            for k in range(2):
                x = n * (0.78 + k * 0.055)
                y = n * 0.49
                radius = n * (0.087 + 0.04 * k)
                draw.arc((x-radius, y-radius, x+radius, y+radius), -46, 46, "#1b3447", AA)
        result = base.resize((self.diameter,) * 2, Image.Resampling.LANCZOS)
        self.frames[key] = result
        return result

    def reaction(self, seconds: float) -> Image.Image:
        """Keep the feet planted between the independently drawn laughing poses."""
        side = self.size
        frame = Image.new("RGBA", (side, side))
        calls = CHARACTERS[NAIWA].calls
        beat = next((call[0] for call in reversed(calls) if seconds >= call[0]), 0)
        phase = min(1.0, (seconds - beat) / 0.27)
        bounce = math.sin(math.pi * phase) ** 2
        enter = max(0, 1 - seconds / 0.13) ** 2
        leave = max(0, min(1, (seconds - 1.34) / 0.22)) ** 2
        y = round(side * (0.11 * (enter + leave) - 0.018 * bounce))
        pose = pose_at(seconds)
        x = side // 4 + round((0, -0.014, 0.012)[pose] * side)
        sprite = self.sprites[pose]
        pad = side // 8
        frame.alpha_composite(self.shadows[pose], (x - pad, y - pad + round(side * 0.018)))
        frame.alpha_composite(sprite, (x, y))
        if pose == 2:
            pen = ImageDraw.Draw(frame)
            for angle in (-50, -8, 34):
                c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                def ray(d):
                    return round(side * (0.46 - d * c)), round(side * (0.18 - d * s))
                line = ray(0.105), ray(0.12 + bounce * 0.06)
                pen.line(line, fill="#543623", width=max(2, round(side * 0.028)))
                pen.line(line, fill="#ffdb69", width=max(1, round(side * 0.017)))
        if enter or leave:
            frame.putalpha(frame.getchannel("A").point(lambda v: round(v * (1-enter-leave))))
        return frame
