"""Windows launch stub for both Crow tools."""
import sys

if __name__ == "__main__":
    if "--code" in sys.argv:
        from crow_overlay_app.ui.reader import main
        main()
    else:
        from crow_overlay_app.ui import overlay
