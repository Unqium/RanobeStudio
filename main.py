"""Windows entry point for Ranobe Studio."""

import os
import sys
import tempfile
import traceback
from pathlib import Path
from time import perf_counter


def run():
    start = perf_counter()
    testing = "--self-test" in sys.argv
    if testing:
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        for k in ("RLD_HOME", "RLE_TEST_HOME", "NT5_HOME", "RS_HOME"):
            os.environ[k] = str(Path(temp.name) / k)
    from studio import (
        ROOT,
        application,
        Studio,
        Qt,
        QLockFile,
        message,
        dark_frame,
        QTimer,
    )

    app = application()
    lock = QLockFile(str(ROOT / "studio.lock"))
    if not lock.tryLock(0):
        message(None, "Ranobe Studio уже открыта.")
        return 1

    def on_error(t, e, tb):
        if testing:
            if sys.stderr:
                traceback.print_exception(t, e, tb)
            os._exit(5)
        message(app.activeWindow(), "Не удалось завершить действие", str(e)[:800])

    sys.excepthook = on_error
    # Warm up Python imports once, without touching any app profile or starting any task.
    import downloader.main, editor.main, novel_translator.main, guide, publisher.ui
    from panorama import temple

    temple()

    w = Studio()
    if testing:
        w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    else:
        dark_frame(w)
    book = len(sys.argv) > 1 and sys.argv[1].lower().endswith(".epub")
    if not book:
        w.entrance.begin()
    w.showFullScreen()
    if testing:
        from checks import verify

        try:
            stats = verify(app, w, Path(temp.name), start)
            if sys.stdout:
                print(stats)
            return 0
        except Exception:
            if sys.stderr:
                traceback.print_exc()
            return 2
        finally:
            w.fx.shutdown()
            w.deleteLater()
            from PyQt6.QtCore import QEvent

            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if book:
        QTimer.singleShot(0, lambda: w.choose_book(Path(sys.argv[1]).resolve()))
    from updater import acknowledge, install

    QTimer.singleShot(0, acknowledge)
    if os.environ.pop("RS_ROLLBACK", ""):
        QTimer.singleShot(
            100,
            lambda: message(
                w, "Обновление не удалось", "Запущена прежняя версия Студии."
            ),
        )
    code = app.exec()
    if not code and w.pending_update:
        try:
            install(Path(sys.executable), *w.pending_update, os.getpid())
        except OSError as ex:
            message(None, "Не удалось запустить обновление", str(ex))
    return code


if __name__ == "__main__":
    sys.exit(run())
