"""Start the standalone code reader."""

from crow_overlay_app.bootstrap import launch


if __name__ == "__main__":
    raise SystemExit(launch(reader=True))
