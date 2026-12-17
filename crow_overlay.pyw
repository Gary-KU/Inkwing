"""Windows launcher. Importing this file never starts a GUI."""

from crow_overlay_app.bootstrap import launch


if __name__ == "__main__":
    raise SystemExit(launch())
