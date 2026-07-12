"""GTK 3 front-end for QDVC Logbook.

Every module in this sub-package is prefixed ``gtk3_`` and imports GTK 3. The
pure core (``qdvc.workspace``, ``qdvc.models``, ``qdvc.cadence``, …) is never
allowed to import anything here; the dependency only ever points inward.
"""
