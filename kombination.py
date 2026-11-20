"""
Gold-Paket: sieben schwache Gold-Signale als EIN Portfolio.
=============================================================

Am 19.11.2026 ist jedes der sieben Gold-Signale (21, 22, 24, 25, 26, 27, 30) einzeln durch die
Pruefung gefallen. Die Frage hier: Sind sie ZUSAMMEN besser? Verschiedenartige Signale (Trend,
Gegenbewegung, Blick auf andere Maerkte) irren sich an verschiedenen Tagen. In einem Paket
koennen sich solche Fehler teilweise ausgleichen.

Die Regel (mit Absicht ohne Stellschraube):
  - Alle sieben Signale aus signale.katalog(), jedes mit seinen Standard-Parametern.
    Es wird NICHT nach den bekannten Ergebnissen ausgesucht - sonst waere das Paket nur ein
    nachtraeglich schoengerechneter Rueckblick.
  - Jedes Signal bekommt ein Siebtel des Platzes. Sind 3 von 7 Signalen "drin", ist das Paket
    zu 3/7 in Gold investiert, der Rest ist Cash.

Was man ehrlich erwarten kann: Ein Paket ist hoechstens so gut wie seine Teile, plus etwas
Ausgleich. Aus sieben Signalen ohne Vorteil wird kein Vorteil. Und: Jedes Umschalten eines
Signals ist eine eigene kleine Order mit eigener Gebuehr.

Im Paper Trading zaehlt das Paket wie jede Regel mit seinem Gewicht: investiert wird ab 0,5,
also wenn mindestens 4 von 7 Signalen drin sind. Das ist groeber als die geprueften Teilgewichte.

Die Idee und was sie widerlegt, steht in HYPOTHESEN.md unter "Gold-Paket".
"""
from __future__ import annotations

import pandas as pd

import signale as s

NAME = "Gold-Paket (7 Signale)"
STANDARD: dict = {}              # keine Parameter
GITTER = [STANDARD]              # genau EINE Variante
VORLAUF = 260


def einzelgewichte(daten: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Eine Spalte je Signal: 1.0 = dieses Signal ist in Gold, 0.0 = Cash."""
    return pd.DataFrame({name: strat(daten, standard)[s.GOLD]
                         for name, (strat, _gitter, standard, _ohne) in s.katalog().items()}).fillna(0.0)


def strategie(daten: dict[str, pd.DataFrame], params: dict | None = None) -> pd.DataFrame:
    """Gewicht in Gold = Anteil der Signale, die gerade 'drin' sind (0, 1/7, 2/7 ... 1)."""
    return einzelgewichte(daten).clip(0.0, 1.0).mean(axis=1).to_frame(s.GOLD)


if __name__ == "__main__":
    import sys
    kurse = s.demo_daten() if "--demo" in sys.argv else s.lade_daten()
    teile = einzelgewichte(kurse).iloc[-1]
    print(f"Gold-Paket, Stand {kurse[s.GOLD].index[-1].date()}"
          f"{' (KUENSTLICHE Kurse)' if '--demo' in sys.argv else ''}:")
    for name, wert in teile.items():
        print(f"  {name:<22} {'drin' if wert > 0 else '-'}")
    print(f"  Paket: zu {teile.mean():.0%} in Gold")
