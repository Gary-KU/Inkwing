"""Dispatch Windows entry points after welcome and language setup on the main thread."""

import sys


def launch(*, reader: bool = False) -> int | None:
    """Keep imports lazy so inspecting either entry point never starts the UI."""
    from crow_overlay_app.config.language import initialize
    from crow_overlay_app.ui.dialogs.welcome import before_launch

    args = sys.argv[1:]
    reader = reader or "--code" in args
    if not before_launch(args, reader=reader):
        return 0
    initialize(args)
    if reader:
        from crow_overlay_app.ui.reader.window import main
    elif "--verify" in args or "--test" in args:
        from tests.smoke import main
    else:
        from crow_overlay_app.ui.overlay.runtime import main
    return main()
