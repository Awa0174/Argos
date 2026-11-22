"""
Chart und Bericht einer Ereignisstudie
======================================

chart()       Tag -5 bis +20 je Fonds: Mittelwert und Median je Familie, mittlere Haelfte der Hauptfamilie.
              Die Luecke (Bezugskurs bis erster handelbarer Kurs) ist gestrichelt, denn sie war nicht handelbar.
fall_chart()  ein einzelnes Ereignis (Fallbeispiel), alle Fonds in einem Bild
tabelle_md()  Zahlen als Tabelle fuer den Bericht (Markdown)

Farben: feste Reihenfolge je Familie (Hauptfamilie blau, Gegenprobe orange, Nebenfamilie gruen), auf hellem Grund
geprueft (auch fuer Farbfehlsichtige). Die Zahlen stehen zusaetzlich als Tabelle im Bericht.
"""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

FLAECHE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_LEISE = "#52514e"
RASTER = "#e4e3df"
FARBEN = ["#2a78d6", "#eb6834", "#1baf7a"]      # Reihenfolge fest: 1. Familie, 2. Familie, 3. Familie
X_EINSTIEG = 1.0


def _x(spalte) -> float:
    """Position im Chart: Schlusskurse vor dem Bezug bei -5..0, der Einstieg (E) bei 1, der k-te Schlusskurs
    danach bei k + 1. So bleibt zwischen Bezug, E und Tag 1 Platz fuer die Beschriftung."""
    if spalte == "E":
        return X_EINSTIEG
    k = float(spalte)
    return k if k <= 0 else k + X_EINSTIEG


def _achse_einrichten(ax, titel: str) -> None:
    ax.set_facecolor(FLAECHE)
    ax.set_title(titel, loc="left", fontsize=10, color=TEXT)
    ax.axhline(0, color=TEXT_LEISE, linewidth=0.8)
    ax.axvline(X_EINSTIEG, color=RASTER, linewidth=1.0, zorder=0)
    ax.grid(axis="y", color=RASTER, linewidth=0.6)
    for seite in ("top", "right"):
        ax.spines[seite].set_visible(False)
    for seite in ("left", "bottom"):
        ax.spines[seite].set_color(RASTER)
    ax.tick_params(colors=TEXT_LEISE, labelsize=8)
    ax.set_xticks([_x(k) for k in (-5, 0, "E", 5, 10, 15, 20)])
    ax.set_xticklabels(["-5", "0", "E", "5", "10", "15", "20"])
    ax.set_xlabel("Handelstage (0 = Bezugskurs, E = erster handelbarer Kurs)", color=TEXT_LEISE, fontsize=8)
    ax.yaxis.set_major_formatter(_prozent())


def _prozent():
    from matplotlib.ticker import FuncFormatter
    return FuncFormatter(lambda v, _: f"{v * 100:+.0f} %".replace("+0 %", "0 %").replace("-0 %", "0 %"))


def _linie(ax, werte: pd.Series, farbe: str, breite: float = 2.0, stil: str = "-", label: str | None = None):
    """Eine Kurve: bis zum Bezug durchgezogen, die Luecke gestrichelt, danach wieder durchgezogen."""
    vor = [s for s in werte.index if s != "E" and float(s) <= 0]
    nach = [s for s in werte.index if s != "E" and float(s) >= 1]
    ax.plot([_x(s) for s in vor], werte[vor].to_numpy(), color=farbe, linewidth=breite, linestyle=stil, label=label)
    ax.plot([0, X_EINSTIEG], [werte[0], werte["E"]], color=farbe, linewidth=breite, linestyle=(0, (2, 2)))
    ax.plot([X_EINSTIEG] + [_x(s) for s in nach], [werte["E"]] + list(werte[nach].to_numpy()), color=farbe,
            linewidth=breite, linestyle=stil)


def _end_beschriftung(ax, eintraege: list[tuple[float, str, str]]) -> None:
    """Namen am rechten Ende der Kurven, mit Mindestabstand, damit sich nichts ueberlappt."""
    if not eintraege:
        return
    unten, oben = ax.get_ylim()
    abstand = (oben - unten) * 0.07
    eintraege = sorted(eintraege)
    plaetze = []
    for y, _, _ in eintraege:
        plaetze.append(max(y, plaetze[-1] + abstand) if plaetze else y)
    for (y, text, farbe), platz in zip(eintraege, plaetze):
        ax.annotate(text, xy=(_x(20), y), xytext=(_x(20) + 0.6, platz), fontsize=8, color=TEXT, va="center",
                    annotation_clip=False, arrowprops={"arrowstyle": "-", "color": farbe, "linewidth": 0.8})


def chart(pfade: dict, familien: dict, datei: str | Path, ueberschrift: str, hinweis: str = "") -> Path:
    """pfade: Fonds -> Familie -> Tabelle der Pfade (Zeilen Ereignisse, Spalten -5..0, 'E', 1..20).
    familien: Familie -> Name (die Reihenfolge bestimmt die Farbe; die erste ist die Hauptfamilie)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fonds = list(pfade)
    breite = max(1, len(fonds))
    fig, achsen = plt.subplots(1, breite, figsize=(5.2 * breite, 4.4), squeeze=False)
    fig.patch.set_facecolor(FLAECHE)
    haupt = next(iter(familien))
    for ax, f in zip(achsen[0], fonds):
        teile = []
        for nr, (fam, name) in enumerate(familien.items()):
            tab = pfade[f].get(fam)
            if tab is None or tab.empty:
                continue
            teile.append(f"{fam} {len(tab)}")
        _achse_einrichten(ax, f"{f}   (Ereignisse: {', '.join(teile) or 'keine'})")
        enden = []
        for nr, (fam, name) in enumerate(familien.items()):
            tab = pfade[f].get(fam)
            if tab is None or tab.empty:
                continue
            farbe = FARBEN[nr % len(FARBEN)]
            if fam == haupt and len(tab) >= 4:
                q1, q3 = tab.quantile(0.25), tab.quantile(0.75)
                xs = [_x(s) for s in tab.columns]
                ordnung = sorted(range(len(xs)), key=lambda i: xs[i])
                ax.fill_between([xs[i] for i in ordnung], [q1.iloc[i] for i in ordnung],
                                [q3.iloc[i] for i in ordnung], color=farbe, alpha=0.12, linewidth=0)
            _linie(ax, tab.median(), farbe, breite=1.2, stil=":")
            mittel = tab.mean()
            _linie(ax, mittel, farbe, label=f"{name} (Mittel)")
            enden.append((float(mittel[20]) if 20 in mittel.index else float(mittel.iloc[-1]), name, farbe))
        _end_beschriftung(ax, enden)
    achsen[0][0].set_ylabel("marktbereinigt seit dem Bezugskurs", color=TEXT_LEISE, fontsize=8)
    griffe, namen = [], []
    for ax in achsen[0]:
        for g, n in zip(*ax.get_legend_handles_labels()):
            if n not in namen:
                griffe.append(g)
                namen.append(n)
    if griffe:
        fig.legend(griffe, namen, loc="lower center", ncol=len(namen), frameon=False, fontsize=8)
    fig.suptitle(ueberschrift, x=0.01, ha="left", fontsize=11, color=TEXT)
    unten = "Gestrichelt: L\u00fccke vom Bezugskurs bis zum ersten handelbaren Kurs (E), nicht handelbar. " \
            "Punktiert: Median je Familie, Fl\u00e4che: mittlere H\u00e4lfte der Hauptfamilie."
    fig.text(0.01, 0.005, (hinweis + "   " if hinweis else "") + unten, fontsize=7, color=TEXT_LEISE)
    fig.tight_layout(rect=(0, 0.08, 1, 0.94))
    datei = Path(datei)
    datei.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(datei, dpi=110, facecolor=FLAECHE)
    plt.close(fig)
    return datei


def fall_chart(pfade: dict, datei: str | Path, ueberschrift: str, hinweis: str = "") -> Path:
    """Ein Ereignis, alle Fonds. pfade: Fonds -> Pfad (Reihe mit -5..0, 'E', 1..20)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    fig.patch.set_facecolor(FLAECHE)
    _achse_einrichten(ax, ueberschrift)
    enden = []
    for nr, (f, pfad) in enumerate(pfade.items()):
        if pfad is None:
            continue
        farbe = FARBEN[nr % len(FARBEN)]
        _linie(ax, pfad, farbe, label=f)
        enden.append((float(pfad[20]), f, farbe))
    _end_beschriftung(ax, enden)
    if enden:
        ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.text(0.01, 0.01, (hinweis + "   " if hinweis else "") +
             "Gestrichelt: L\u00fccke bis zum ersten handelbaren Kurs.",
             fontsize=7, color=TEXT_LEISE)
    fig.tight_layout(rect=(0, 0.05, 0.93, 1))
    datei = Path(datei)
    datei.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(datei, dpi=110, facecolor=FLAECHE)
    plt.close(fig)
    return datei


def pz(x, stellen: int = 2, vorzeichen: bool = True) -> str:
    """0.0123 -> '+1,23 %' (ohne Vorzeichen: '1,23 %'). Fehlt der Wert: '-'."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "-"
    return f"{x * 100:{'+' if vorzeichen else ''}.{stellen}f} %".replace(".", ",")


def pwert(p, grenze: float = 0.05) -> str:
    """p-Wert mit drei Stellen, sehr kleine als '< 0,001'. Wuerde das Runden einen Wert auf die andere Seite der
    Grenze schieben (0,0498 als '0,050'), stehen so viele Stellen da, wie noetig sind."""
    if p is None or (isinstance(p, float) and math.isnan(p)):
        return "-"
    if p < 0.0005:
        return "< 0,001"
    for stellen in range(3, 9):
        text = f"{p:.{stellen}f}"
        if (float(text) < grenze) == (p < grenze):
            break
    return text.replace(".", ",")


def tabelle_md(zeilen: list[dict], spalten: list[tuple[str, str]]) -> str:
    """zeilen: dicts, spalten: (Schluessel, Ueberschrift). Ergebnis: Markdown-Tabelle."""
    kopf = "| " + " | ".join(u for _, u in spalten) + " |"
    linie = "|" + "|".join("---" for _ in spalten) + "|"
    rumpf = ["| " + " | ".join(str(z.get(k, "")) for k, _ in spalten) + " |" for z in zeilen]
    return "\n".join([kopf, linie] + rumpf)
