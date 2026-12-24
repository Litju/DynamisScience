import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")   # models run side by side; without this they fight for the processor

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from . import look  # noqa: E402
from .window import Window  # noqa: E402


def main(argv: list[str]) -> int:
    app = QApplication(sys.argv[:1])
    app.setOrganizationName("DynamisScience")
    app.setApplicationName("DynamisScience Lab")
    look.apply(app)
    remembered = QSettings()
    folder = argv[0] if argv else remembered.value("workspace")
    if not folder or not Path(folder).parent.is_dir():
        # Always the person's choice: a silent default would fill the system disk.
        folder = QFileDialog.getExistingDirectory(None, "Choose an empty folder for this workspace, on a disk with room")
        if not folder:
            return 0
    try:
        window = Window(folder)
    except Exception as error:  # noqa: BLE001  a damaged or foreign folder must not end in silence
        QMessageBox.critical(None, "DynamisScience", f"This workspace could not be opened.\n\n{error}")
        if folder == remembered.value("workspace"):   # ask again next time
            remembered.remove("workspace")
        return 1
    remembered.setValue("workspace", str(Path(folder).resolve()))
    app.styleHints().colorSchemeChanged.connect(lambda _: (look.apply(app), window.refresh()))
    window.resize(1440, 900)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
