"""Start the standalone code reader."""

import sys

if __name__ == "__main__":
    from crow_overlay_app.config.language import initialize
    from crow_overlay_app.ui.welcome import before_launch

    if not before_launch(sys.argv[1:], reader=True):
        raise SystemExit(0)
    initialize(sys.argv[1:])
    from crow_overlay_app.ui.reader import main

    main()
