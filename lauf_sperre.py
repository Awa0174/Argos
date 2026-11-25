"""Eine Betriebssystem-Sperre fuer gleichzeitige Argos-Laeufe."""
from contextlib import contextmanager
import os


@contextmanager
def exklusiver_lauf(pfad):
    with open(pfad, "a+b") as datei:
        datei.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(datei.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(datei, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as fehler:
            raise SystemExit(f"Exklusiver Zugriff auf {pfad.name} fehlgeschlagen: {fehler}") from fehler
        yield
