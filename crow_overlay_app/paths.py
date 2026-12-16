"""Installed and source-tree paths without consulting user settings."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "packaging" / "crow.ico"
CODE_ENTRY = ROOT / "crow_code.pyw"
