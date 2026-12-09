"""python -m argos_ki daten [--holen] | studie [--demo] | meta [--demo]"""
from __future__ import annotations

import sys


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("daten", "studie", "meta"):
        print(__doc__)
        print("  daten    Datencheck der ETFs (rechnet keine Renditen)")
        print("  studie   Argos v1: Vorwärtstest, Vergleiche, Bericht (der erste echte Lauf zählt)")
        print("  meta     Argos v2: Meta-Labeling auf dem Trendfilter (der erste echte Lauf zählt)")
        return 2
    if argv[0] == "daten":
        from argos_ki import datencheck
        return datencheck.main(argv[1:])
    if argv[0] == "meta":
        from argos_ki import meta
        return meta.main(argv[1:])
    from argos_ki import studie
    return studie.main(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
