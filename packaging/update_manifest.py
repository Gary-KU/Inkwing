"""Build the optional GitHub release asset locally from the final installer and release notes."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crow_overlay_app.updates.release import MANIFEST_NAME, Release, UpdateError


def build(installer: Path, notes: Path) -> bytes:
    match = re.fullmatch(r"Inkwing-Setup-([0-9.]+)-x64\.exe", installer.name)
    if not match:
        raise ValueError("Expected Inkwing-Setup-X.Y.Z-x64.exe")
    text = notes.read_text(encoding="utf-8-sig").strip()
    with installer.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    release = Release(match[1], text, installer.stat().st_size, digest)
    metadata = {
        "tag_name": f"v{release.version}",
        "draft": False,
        "prerelease": False,
        "html_url": release.page,
        "body": release.notes,
        "assets": [
            {
                "name": release.filename,
                "state": "uploaded",
                "size": release.size,
                "digest": f"sha256:{release.sha256}",
                "browser_download_url": release.url,
            }
        ],
    }
    data = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(data) > 1024 * 1024:
        raise ValueError("Release metadata exceeds 1 MiB")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    parser.add_argument("notes", type=Path, help="UTF-8 release notes published on GitHub")
    parser.add_argument(
        "--output", type=Path, help=f"Path to {MANIFEST_NAME} (default: beside installer)"
    )
    args = parser.parse_args()
    output = args.output or args.installer.with_name(MANIFEST_NAME)
    if output.name != MANIFEST_NAME or output.resolve() == args.notes.resolve():
        parser.error(f"Use a separate {MANIFEST_NAME} as the output")
    try:
        output.write_bytes(build(args.installer, args.notes))
    except (OSError, ValueError, UpdateError) as exc:
        parser.error(str(exc))
    print(output)


if __name__ == "__main__":
    main()
