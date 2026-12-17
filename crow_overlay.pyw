"""Windows launcher. Importing this file never starts a GUI."""

import sys


def launch() -> int | None:
    from crow_overlay_app.config.language import initialize
    from crow_overlay_app.ui.welcome import before_launch

    if not before_launch(sys.argv[1:]):
        return 0
    initialize(sys.argv[1:])
    if "--code" in sys.argv:
        from crow_overlay_app.ui.reader import main
    elif "--verify" in sys.argv or "--test" in sys.argv:
        from tests.smoke import main
    else:
        from crow_overlay_app.ui.overlay import main
    return main()


if __name__ == "__main__":
    raise SystemExit(launch())
