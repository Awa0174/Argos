"""Erfundene Kurse fuer Demo und Tests. Sie tragen nie den Namen SPY, sondern ERFUNDEN, und als Herkunft 'demo'."""
from __future__ import annotations

import datetime as dt
import random
from pathlib import Path

from echtdaten import archiv
from ereignisse import kalender

NAME = "ERFUNDEN"
HERKUNFT = "demo"
ABRUF = dt.datetime(2026, 11, 21, 12, 0, tzinfo=dt.timezone.utc)


def kurstabelle(von: str = "2012-01-03", bis: str = "2022-03-31", seed: int = 7, nach_grenze=None) -> bytes:
    """CSV wie im Archiv (Date,Open,High,Low,Close,Adj Close,Volume,Dividends,Stock Splits), eine Zeile je Handelstag.
    nach_grenze: Datum; ab dort stehen nur noch Datum und Unsinn in den Zeilen (fuer den Test 'nichts gedeutet')."""
    zufall = random.Random(seed)
    zeilen = ["Date,Open,High,Low,Close,Adj Close,Volume,Dividends,Stock Splits"]
    schluss = 100.0
    for tag in kalender.handelstage(von, bis):
        tag = tag.date()
        if nach_grenze is not None and tag >= nach_grenze:
            zeilen.append(f"{tag},Unsinn,-1,,nan,x,y,z,w")
            continue
        eroeffnung = schluss * (1 + zufall.gauss(0, 0.004))
        schluss = eroeffnung * (1 + zufall.gauss(0.0003, 0.01))
        hoch = max(eroeffnung, schluss) * (1 + abs(zufall.gauss(0, 0.003)))
        tief = min(eroeffnung, schluss) * (1 - abs(zufall.gauss(0, 0.003)))
        dividende = round(schluss * 0.004, 4) if tag.month in (3, 6, 9, 12) and 15 <= tag.day <= 21 \
            and tag.weekday() == 4 else 0.0
        zeilen.append(f"{tag},{eroeffnung!r},{hoch!r},{tief!r},{schluss!r},{schluss!r},1000,{dividende!r},0.0")
    return ("\n".join(zeilen) + "\n").encode("utf-8")


def archiv_anlegen(ordner: Path, inhalt: bytes | None = None, name: str = NAME, herkunft: str = HERKUNFT,
                   zeit: dt.datetime = ABRUF) -> Path:
    """Legt einen erfundenen Abruf in einem (Wegwerf-)Archiv ab, genau wie echtdaten.quellen.abruf_kurse."""
    return archiv.ablegen("kurse", name, inhalt if inhalt is not None else kurstabelle(), "csv",
                          adresse=herkunft, hinweis="erfundene Uebungskurse (demo)", ordner=ordner, zeit=zeit)
