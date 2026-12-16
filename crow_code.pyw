"""Start the standalone code reader."""

import sys

if __name__ == "__main__":
    from crow_overlay_app.config.language import initialize

    initialize(sys.argv[1:])
    from crow_overlay_app.ui.reader import main

    main()
