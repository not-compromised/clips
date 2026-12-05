"""The installed Clips: Clips.exe opens the window, and `Clips.exe watch` or `clips-cli.exe make ...`
run shorts.py's commands, as `python shorts.py ...` does in a source copy."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    import velopack
    velopack.App().set_auto_apply_on_startup(False).run()
    import shorts
    shorts.bring_in_old_copy()
    if len(sys.argv) > 1:
        shorts.main()
        return
    import updates
    updates.apply_waiting()
    import app
    app.main()


if __name__ == "__main__":
    main()
