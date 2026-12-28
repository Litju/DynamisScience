# Third-party licensing for the Windows build

This notice applies to the DynamisScience PyInstaller `--onedir` bundle and
Inno Setup installer. The notice ships beside
`DynamisScience.exe`; per-package license files are retained by the build when
present in the installed distributions.

## Python and application libraries

The installer includes this notice and the principal license references for
the bundled runtime dependencies:

| Component | License |
|---|---|
| Python | [Python Software Foundation License](https://docs.python.org/3/license.html) |
| Tcl/Tk (file and message dialogs) | [Tcl/Tk License](https://www.tcl-lang.org/software/tcltk/license.html) |
| NumPy | [BSD 3-Clause](https://numpy.org/doc/stable/license.html) |
| SciPy | [BSD 3-Clause](https://github.com/scipy/scipy/blob/main/LICENSE.txt) |
| statsmodels | [BSD 3-Clause](https://github.com/statsmodels/statsmodels/blob/main/LICENSE.txt) |
| Polars | [MIT](https://github.com/pola-rs/polars/blob/main/LICENSE) |
| PyArrow | [Apache 2.0](https://github.com/apache/arrow/blob/main/LICENSE.txt) |
| DuckDB | [MIT](https://github.com/duckdb/duckdb/blob/main/LICENSE) |
| Pydantic | [MIT](https://github.com/pydantic/pydantic/blob/main/LICENSE) |
| openpyxl | [MIT](https://openpyxl.readthedocs.io/en/stable/) |
| PyInstaller bootloader | [GPLv2-or-later with PyInstaller exception](https://github.com/pyinstaller/pyinstaller/blob/develop/COPYING.txt) |

The build tooling is not required at runtime. This project does not modify
third-party scientific libraries. Their copyright notices and
upstream license files are retained in the installer bundle.

## Inno Setup

Inno Setup 6.7.3 is used only to build the Windows installer and is not bundled
into the installed application. Its license permits commercial use subject to
the stated copyright and redistribution conditions; the installer build keeps
the Inno Setup copyright and source attribution in this documentation. The
compiler is not shipped with the application. See the [official license](https://jrsoftware.org/files/is/license.txt) for the copyright and redistribution conditions.

## Dataset rights and private state

The installer contains the deterministic synthetic `DS-SYNTH-001` fixture for
demonstration and regression workflows. It contains no Mendeley or MoveSmart
research records. Real snapshots, SQLite research records, user-authored
projects, and operational history remain in the separately configured
`DYNAMISSCIENCE_DATA_ROOT`; installing or uninstalling the application must
not modify or remove that directory.
