# DynamisStats

`dynamis-stats` is the separately packaged local statistical authority for the Dynamis suite. The core is pure Python. Array-based contrasts and selected confidence bounds use the pinned optional `inference` dependencies. The package does not start a service or run an external worker. Product adapters retain measurement eligibility, rights, identity, disclosure, historical replay and domain policy.

`dynamis_stats.registry.REGISTRY` exposes immutable method references and capability status. Quantities, pairing, independent units, input ordering and units must already be declared by the caller. A registered method is a candidate for the recorded design. The catalogue does not claim empirical validation or product acceptance.

## Offline artifacts

Use the existing Python 3.12 environment with setuptools 84.2.1 and uv. From a committed package tree, run `python packages/dynamis-stats/build_offline.py <existing-private-output-directory>`. The build stages package inputs on the output volume, runs uv without downloads, and tests an import straight from the wheel using Python in isolated mode with site packages disabled. The receipt records the exact source commit, input and wheel hashes, registry, platform and a process timing sample. Keep the previous wheel and receipt together for rollback. A tested wheel does not authorize publication.

The `inference.lock.txt` hashes select exact NumPy and SciPy binary wheels for CPython 3.12 on x86-64 Windows or glibc-based Linux. Populate only an approved private wheelhouse and verify dependency hashes on installation. The lock identifies artifacts. It does not certify both platforms or supply third-party wheels. NumPy and SciPy distribute their own license inventories in wheel metadata and license files. Setuptools is a build dependency under MIT. DynamisStats follows the proprietary licence in the repository root.
