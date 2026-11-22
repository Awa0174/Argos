"""
Boersenkalender der NYSE: Wann wird gehandelt, und wann konnte man nach einer Nachricht zum ersten Mal handeln?
===========================================================================================================

Eine Ereignisstudie muss wissen, ab welchem Kurs man nach einer Nachricht wirklich kaufen konnte. Dafuer reicht
"der naechste Tag in der Kurstabelle" nicht: Die Tabelle kennt keine Uhrzeiten, keine Feiertage, die noch nicht
in ihr stehen, und keine verkuerzten Tage. Dieser Kalender kennt sie fuer die New Yorker Boerse ab 1990.

Was hier steht:
  - die festen Feiertage der NYSE nach ihren Regeln (Neujahr, Martin Luther King, Presidents Day, Karfreitag,
    Memorial Day, Juneteenth ab 2022, 4. Juli, Labor Day, Thanksgiving, Weihnachten) mit der Verschiebung auf
    Freitag oder Montag, wenn der Tag auf ein Wochenende faellt. Faellt Neujahr auf einen Samstag, bleibt die
    Boerse am Freitag davor offen (Regel der NYSE).
  - die besonderen Schliessungen seit 1990 (zum Beispiel 11. bis 14.09.2001, Hurrikan Sandy 2012, Trauertage).
  - die verkuerzten Tage nach den Regeln der NYSE (Schluss 13:00, bis 1992 14:00):
      der Freitag nach Thanksgiving (ab 1992),
      der 24. Dezember, wenn er auf Montag bis Donnerstag faellt,
      der 3. Juli an einem Montag, Dienstag oder Donnerstag (ab 1995), an einem Mittwoch erst ab 2013,
      der 5. Juli an einem Freitag (1995 bis 2012),
      dazu einzeln: 26.12.1997, 31.12.1999 und 26.12.2003.
    Quelle: der NYSE-Kalender (XNYS) des Pakets exchange_calendars, Fassung 4.13.3. Voll gehandelt wurde zum
    Beispiel am 02.07.2015, am 05.07.2019 und am 26.12.2008.

Uhrzeiten (New York): Eroeffnung 9:30, Schluss 16:00 (verkuerzt 13:00). Orders zum Schlusskurs nimmt die NYSE
bis 15:50 an, an verkuerzten Tagen bis 12:50 (so steht es in HYPOTHESEN.md; an den verkuerzten Tagen vor 1993,
die erst um 14:00 schlossen, ist 12:50 vorsichtig frueh).

Die Zeitregel der Studien (HYPOTHESEN.md, "Studie: Oel-Angebotsschocks"):
  bezugstag(bekannt_ab)            letzter Handelstag, dessen Schluss VOR dem Beginn des Nachrichtenfensters lag
  erster_handel(bekannt_bis)       erster Kurs, zu dem man mindestens REAKTION (15 Minuten) nach dem Ende des
                                   Fensters handeln konnte: Eroeffnung, sonst Schlusskurs desselben Tages, sonst
                                   die naechste Eroeffnung
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache

import pandas as pd
from dateutil.easter import easter

ZONE = "America/New_York"
ERSTES_JAHR = 1990
LETZTES_JAHR = 2035
EROEFFNUNG = dt.time(9, 30)
SCHLUSS = dt.time(16, 0)
SCHLUSS_KURZ = dt.time(13, 0)
SCHLUSS_KURZ_BIS_1992 = dt.time(14, 0)
ANNAHME_SCHLUSSKURS = dt.time(15, 50)        # letzte Annahme fuer Orders zum Schlusskurs
ANNAHME_SCHLUSSKURS_KURZ = dt.time(12, 50)   # an verkuerzten Tagen (HYPOTHESEN.md), auch vor 1993
REAKTION = pd.Timedelta(minutes=15)          # so lange braucht man mindestens, um auf eine Nachricht zu handeln

# Besondere Schliessungen der NYSE seit 1990 (ganze Tage, ausserhalb der festen Feiertage)
SONDER_GESCHLOSSEN = {
    dt.date(1994, 4, 27): "Trauertag Richard Nixon",
    dt.date(2001, 9, 11): "Anschlaege vom 11. September",
    dt.date(2001, 9, 12): "Anschlaege vom 11. September",
    dt.date(2001, 9, 13): "Anschlaege vom 11. September",
    dt.date(2001, 9, 14): "Anschlaege vom 11. September",
    dt.date(2004, 6, 11): "Trauertag Ronald Reagan",
    dt.date(2007, 1, 2): "Trauertag Gerald Ford",
    dt.date(2012, 10, 29): "Hurrikan Sandy",
    dt.date(2012, 10, 30): "Hurrikan Sandy",
    dt.date(2018, 12, 5): "Trauertag George H. W. Bush",
    dt.date(2025, 1, 9): "Trauertag Jimmy Carter",
}

# Verkuerzte Tage, die keiner festen Regel folgen (Schluss 13:00)
SONDER_KURZ = {
    dt.date(1997, 12, 26): "Tag nach Weihnachten",
    dt.date(1999, 12, 31): "Silvester vor dem Jahr 2000",
    dt.date(2003, 12, 26): "Tag nach Weihnachten",
}


def _verschoben(tag: dt.date, samstag_auf_freitag: bool = True) -> dt.date | None:
    """Feiertag am Wochenende: Samstag -> Freitag davor, Sonntag -> Montag danach."""
    if tag.weekday() == 5:
        return tag - dt.timedelta(days=1) if samstag_auf_freitag else None
    if tag.weekday() == 6:
        return tag + dt.timedelta(days=1)
    return tag


def _n_ter_wochentag(jahr: int, monat: int, wochentag: int, n: int) -> dt.date:
    """n-ter Wochentag im Monat (wochentag 0 = Montag). n = -1: der letzte."""
    if n > 0:
        erster = dt.date(jahr, monat, 1)
        return erster + dt.timedelta(days=(wochentag - erster.weekday()) % 7 + 7 * (n - 1))
    naechster = dt.date(jahr + (monat == 12), monat % 12 + 1, 1)
    letzter = naechster - dt.timedelta(days=1)
    return letzter - dt.timedelta(days=(letzter.weekday() - wochentag) % 7)


@lru_cache(maxsize=None)
def feiertage(jahr: int) -> dict[dt.date, str]:
    """Alle Tage, an denen die NYSE in diesem Jahr geschlossen ist (ohne Wochenenden). Tag -> Grund."""
    tage: dict[dt.date, str] = {}
    neujahr = _verschoben(dt.date(jahr, 1, 1), samstag_auf_freitag=False)
    if neujahr is not None:
        tage[neujahr] = "Neujahr"
    if jahr >= 1998:
        tage[_n_ter_wochentag(jahr, 1, 0, 3)] = "Martin Luther King Day"
    tage[_n_ter_wochentag(jahr, 2, 0, 3)] = "Presidents Day"
    tage[easter(jahr) - dt.timedelta(days=2)] = "Karfreitag"
    tage[_n_ter_wochentag(jahr, 5, 0, -1)] = "Memorial Day"
    if jahr >= 2022:
        tage[_verschoben(dt.date(jahr, 6, 19))] = "Juneteenth"
    tage[_verschoben(dt.date(jahr, 7, 4))] = "Unabhaengigkeitstag"
    tage[_n_ter_wochentag(jahr, 9, 0, 1)] = "Labor Day"
    tage[_n_ter_wochentag(jahr, 11, 3, 4)] = "Thanksgiving"
    tage[_verschoben(dt.date(jahr, 12, 25))] = "Weihnachten"
    for tag, grund in SONDER_GESCHLOSSEN.items():
        if tag.year == jahr:
            tage[tag] = grund
    return tage


def _als_tag(wert) -> dt.date:
    return pd.Timestamp(wert).date()


def _pruefe_jahr(tag: dt.date) -> None:
    if not ERSTES_JAHR <= tag.year <= LETZTES_JAHR:
        raise ValueError(f"Der Boersenkalender reicht von {ERSTES_JAHR} bis {LETZTES_JAHR}, nicht bis {tag}.")


def ist_handelstag(wert) -> bool:
    tag = _als_tag(wert)
    _pruefe_jahr(tag)
    return tag.weekday() < 5 and tag not in feiertage(tag.year)


def handelstage(von, bis) -> pd.DatetimeIndex:
    """Alle Handelstage von 'von' bis 'bis' (beide eingeschlossen), ohne Uhrzeit und ohne Zeitzone."""
    alle = pd.date_range(pd.Timestamp(von).normalize(), pd.Timestamp(bis).normalize(), freq="D")
    return pd.DatetimeIndex([t for t in alle if ist_handelstag(t)])


def schlusszeit(wert) -> dt.time:
    """Uhrzeit des Schlusses an diesem Handelstag (New York): 16:00, an verkuerzten Tagen 13:00 (bis 1992 14:00)."""
    tag = _als_tag(wert)
    if not ist_handelstag(tag):
        raise ValueError(f"{tag} ist kein Handelstag der NYSE.")
    kurz = SCHLUSS_KURZ if tag.year >= 1993 else SCHLUSS_KURZ_BIS_1992
    if tag in SONDER_KURZ:
        return SCHLUSS_KURZ
    if tag.month == 11 and tag.year >= 1992 and tag == _n_ter_wochentag(tag.year, 11, 3, 4) + dt.timedelta(days=1):
        return kurz
    if (tag.month, tag.day) == (12, 24) and tag.weekday() <= 3:
        return kurz
    if (tag.month, tag.day) == (7, 3) and tag.year >= 1995 and \
            (tag.weekday() in (0, 1, 3) or (tag.weekday() == 2 and tag.year >= 2013)):
        return SCHLUSS_KURZ
    if (tag.month, tag.day) == (7, 5) and 1995 <= tag.year <= 2012 and tag.weekday() == 4:
        return SCHLUSS_KURZ
    return SCHLUSS


def ist_kurzer_tag(wert) -> bool:
    """Schloss die NYSE an diesem Tag frueher als um 16:00? Regeln siehe oben."""
    tag = _als_tag(wert)
    return ist_handelstag(tag) and schlusszeit(tag) != SCHLUSS


def _naechster(tag: dt.date, schritt: int) -> dt.date:
    """Der naechste Handelstag vor (schritt -1) oder nach (schritt +1) 'tag'."""
    t = tag + dt.timedelta(days=schritt)
    while not ist_handelstag(t):
        t += dt.timedelta(days=schritt)
    return t


def _zeitpunkt(tag: dt.date, uhrzeit: dt.time) -> pd.Timestamp:
    return pd.Timestamp(dt.datetime.combine(tag, uhrzeit)).tz_localize(ZONE)


def eroeffnung(wert) -> pd.Timestamp:
    return _zeitpunkt(_als_tag(wert), EROEFFNUNG)


def schluss(wert) -> pd.Timestamp:
    """Schluss dieses Handelstages (16:00, an verkuerzten Tagen frueher)."""
    tag = _als_tag(wert)
    return _zeitpunkt(tag, schlusszeit(tag))


def annahmeschluss(wert) -> pd.Timestamp:
    """Bis wann eine Order zum Schlusskurs dieses Tages angenommen wird: 15:50, an verkuerzten Tagen 12:50."""
    tag = _als_tag(wert)
    return _zeitpunkt(tag, ANNAHME_SCHLUSSKURS_KURZ if ist_kurzer_tag(tag) else ANNAHME_SCHLUSSKURS)


def _zeit_mit_zone(wert) -> pd.Timestamp:
    """Zeitpunkt mit Zeitzone. Ohne Zeitzone gibt es einen Fehler: 8:30 in New York ist 14:30 in Berlin."""
    t = pd.Timestamp(wert)
    if t.tzinfo is None:
        raise ValueError(f"Zeit ohne Zeitzone: {wert!r}. Bitte mit Abstand zu UTC angeben, "
                         "z. B. 2016-11-30T14:00+01:00.")
    return t.tz_convert(ZONE)


def bezugstag(bekannt_ab) -> pd.Timestamp:
    """Letzter Handelstag, dessen Schlusskurs VOR 'bekannt_ab' feststand (die Nachricht war da noch nicht bekannt).
    Rueckgabe: der Tag (ohne Uhrzeit, ohne Zeitzone)."""
    t = _zeit_mit_zone(bekannt_ab)
    tag = t.date()
    if not (ist_handelstag(tag) and schluss(tag) < t):
        tag = _naechster(tag, -1)
    return pd.Timestamp(tag)


def erster_handel(bekannt_bis, reaktion: pd.Timedelta = REAKTION) -> tuple[pd.Timestamp, str]:
    """Erster Kurs, zu dem man nach der Nachricht handeln konnte. 'bekannt_bis' ist der spaeteste Zeitpunkt,
    zu dem die Nachricht sicher oeffentlich war. Danach braucht man 'reaktion' Zeit.
    Rueckgabe: (Tag ohne Uhrzeit, "eroeffnung" oder "schluss")."""
    t = _zeit_mit_zone(bekannt_bis) + reaktion
    tag = t.date()
    if ist_handelstag(tag):
        if t <= eroeffnung(tag):
            return pd.Timestamp(tag), "eroeffnung"
        if t <= annahmeschluss(tag):
            return pd.Timestamp(tag), "schluss"
    return pd.Timestamp(_naechster(tag, +1)), "eroeffnung"


def zeitpunkt_des_kurses(tag, art: str) -> pd.Timestamp:
    """Uhrzeit eines Kurses: art "eroeffnung" oder "schluss"."""
    if art == "eroeffnung":
        return eroeffnung(tag)
    if art == "schluss":
        return schluss(tag)
    raise ValueError(f"unbekannte Kursart {art!r} (erlaubt: eroeffnung, schluss)")
