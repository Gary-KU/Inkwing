"""Manual Windows CPU benchmark using synthetic pixels and the real offline pack.

Run `py -3.12 -B -m tests.bench_translation --pack <offline directory>`.
Times begin just before WorkerPool.submit and end when the OCR preview and
then the completed in-place layer arrive. They include copying, queueing and
scheduling, but exclude sample generation, screen capture, Tk and display.
Each group uses distinct OCR strings. An immediate repeat measures reuse of
the previous OCR result and either the term table or the translation cache.
"""

import argparse
import os
from itertools import count
from math import ceil
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import requests
from crow_overlay_app.ocr import tesseract
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import offline
from crow_overlay_app.translate.workers import WorkerPool
from crow_overlay_app.ui.overlay import projection
from PIL import Image, ImageDraw, ImageFont

LABELS = (
    "Download",
    "Settings",
    "Open file",
    "Cancel",
    "Continue",
    "Save changes",
    "Close",
    "Delete",
    "Upload",
    "New folder",
    "Copy link",
    "Search",
    "Preview",
    "Next",
    "Retry",
    "Print",
    "Rename",
    "Save as",
    "Open folder",
    "Share",
)


def image_for(text: str, *, chinese: bool = False) -> Image.Image:
    font = ImageFont.truetype("msyh.ttc" if chinese else "arial.ttf", 22)
    lines = text.splitlines()
    width = ceil(max(map(font.getlength, lines))) + 40
    image = Image.new("RGB", (width, 34 + 30 * len(lines)), "white")
    draw = ImageDraw.Draw(image)
    for n, line in enumerate(lines):
        draw.text((20, 16 + 30 * n), line, font=font, fill="black")
    return image


def groups(n: int):
    numbers = range(320, 320 + n)
    yield "EN label", LABELS[:n], 0
    yield "EN sentence", [f"Keep the window open until file {i} is ready." for i in numbers], 1
    yield (
        "EN paragraph",
        [
            f"The application will save a copy of document {i}.\n"
            "Keep this window open while the download runs.\n"
            "When the download is complete, open the folder\n"
            "and check the new file before closing the window."
            for i in numbers
        ],
        1,
    )
    yield "ZH sentence", [f"请在第{i}个文件下载完成后关闭窗口。" for i in numbers], 1


class MeteredClient(offline.OfflineClient):
    calls = 0

    def translate(self, *args, **kwargs):
        self.calls += 1
        return super().translate(*args, **kwargs)


def measure(pool, ticket, image):
    start = perf_counter()
    pool.submit(ticket, image, None, 0, tr.OFFLINE_PACK)
    preview = pool.results.get(timeout=20)
    ocr = perf_counter()
    if preview.task_id != ticket or preview.text is not None or not preview.original:
        raise RuntimeError(f"OCR failed at {ticket}: {preview.note}")
    result = pool.results.get(timeout=20)
    done = perf_counter()
    if result.task_id != ticket or not result.text or not result.layers or result.layers[0] is None:
        raise RuntimeError(f"Missing in-place layer at {ticket}: {result.note}")
    return (ocr - start) * 1000, (done - start) * 1000, preview.original


def quantiles(samples):
    ordered = sorted(samples)
    return " / ".join(f"{ordered[ceil(q * len(samples)) - 1]:.1f}" for q in (0.5, 0.95))


def run(n: int):
    client = MeteredClient()
    pool = WorkerPool(projection.render, translator=tr.Translator(offline=client))
    ticket = count()
    pool.start()
    try:
        for title, text in (
            ("First EN", "Please keep this window open."),
            ("First ZH", "请保持窗口打开，直到文件下载完成。"),
        ):
            ocr, total, _ = measure(pool, next(ticket), image_for(text, chinese="ZH" in title))
            print(f"{title} (excluded): OCR preview {ocr:.1f} ms, total {total:.1f} ms", flush=True)
        print(f"n={n} pairs/group, P50 / P95 in ms, nearest rank")
        print("Input | OCR preview | Warm new total | Immediate repeat total")
        for title, examples, expected_calls in groups(n):
            previews, totals, repeats, seen = [], [], [], set()
            for sample in examples:
                image = image_for(sample, chinese=title.startswith("ZH"))
                before = client.calls
                ocr, total, recognized = measure(pool, next(ticket), image)
                if recognized in seen or client.calls - before != expected_calls:
                    raise RuntimeError(f"Unexpected cache or model path for {recognized!r}")
                seen.add(recognized)
                _, repeat, again = measure(pool, next(ticket), image)
                if again != recognized or client.calls - before != expected_calls:
                    raise RuntimeError("Identical input did not reuse its result")
                previews.append(ocr)
                totals.append(total)
                repeats.append(repeat)
            print(
                title,
                quantiles(previews),
                quantiles(totals),
                quantiles(repeats),
                sep=" | ",
                flush=True,
            )
    finally:
        pool.close()
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pack",
        type=Path,
        default=Path(os.environ["LOCALAPPDATA"]) / "Programs/Crow Overlay/offline",
    )
    parser.add_argument("--samples", type=int, default=len(LABELS))
    args = parser.parse_args()
    if not 1 <= args.samples <= len(LABELS):
        parser.error(f"--samples must be between 1 and {len(LABELS)}")
    pack = args.pack.resolve()
    runtime = pack.parent / "runtime"
    if not (runtime / tesseract.DLL_NAME).is_file():
        runtime = tesseract.runtime_directory()
    with (
        patch.object(offline, "executable", return_value=pack / "CrowOffline.exe"),
        patch.object(tesseract, "runtime_directory", return_value=runtime),
        patch.object(
            requests.Session, "send", side_effect=RuntimeError("No HTTP in benchmark")
        ) as http,
    ):
        if not offline.installed() or not (runtime / tesseract.DLL_NAME).is_file():
            parser.error("A trusted two-way offline pack and OCR runtime are required")
        run(args.samples)
        http.assert_not_called()


if __name__ == "__main__":
    main()
