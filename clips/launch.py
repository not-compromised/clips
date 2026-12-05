"""The installed Clips: Clips.exe opens the window, `Clips.exe watch` or `clips-cli.exe make ...` run
shorts.py's commands, as `python shorts.py ...` does in a source copy, and `Clips.exe backup` runs backup.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    import velopack
    restarted = []

    def leaving(version):
        import app
        app.tasks_leave_with_this_copy()

    velopack.App().set_auto_apply_on_startup(False).on_restarted(restarted.append) \
        .on_before_uninstall_fast_callback(leaving).run()
    import shorts
    import updates
    if not restarted and updates.updating():  # Velopack's own reopening after a swap is the one to open
        if len(sys.argv) > 1:
            print("Clips is putting in an update. Try again in a couple of minutes.", file=sys.stderr)
            sys.exit(75)
        return  # a window: Velopack opens Clips itself once the update is in
    shorts.bring_in_old_copy()
    if len(sys.argv) > 1:
        if sys.argv[1] == "backup":
            import backup
            sys.exit(backup.main(sys.argv[2:]))
        shorts.main()
        return
    updates.apply_waiting(restarted=bool(restarted))
    import app
    app.main()


if __name__ == "__main__":
    main()
