"""Installed and source-tree paths without consulting user settings."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "packaging" / "crow.ico"
COMPANION_ASSETS = ROOT / "packaging" / "companions"
OVERLAY_ENTRY = ROOT / "crow_overlay.pyw"
CODE_ENTRY = ROOT / "crow_code.pyw"
# Relative to LOCALAPPDATA, distinct from both installation directories.
TEMP_SUBDIR = Path("Temp") / "Inkwing"
