"""Windows launcher. Importing this file never starts a GUI."""

from inkwing.bootstrap import launch


if __name__ == "__main__":
    raise SystemExit(launch())
