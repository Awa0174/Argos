"""Paarweise Auswertung und Bestehensgrenzen des registrierten Aktien-ORB."""
from collections import Counter

import numpy as np


ARME = ("strategie", "vergleich")


def _mittel(werte):
    return float(np.mean(werte)) if werte else None


def _intervall(differenzen, blocklaenge, wiederholungen, seed):
    """Ziehe rollende Blöcke über die vollständige Sitzungsachse samt Lücken."""
    anzahl = len(differenzen)
    if anzahl < blocklaenge:
        return None
    rng = np.random.default_rng(seed)
    bloecke = (anzahl + blocklaenge - 1) // blocklaenge
    start = rng.integers(0, anzahl - blocklaenge + 1, size=(wiederholungen, bloecke))
    index = (start[..., None] + np.arange(blocklaenge)).reshape(wiederholungen, -1)[:, :anzahl]
    stichproben = differenzen[index]
    gueltige = np.isfinite(stichproben).sum(axis=1)
    mit_tagen = gueltige > 0
    if not mit_tagen.any():
        return None
    mittel = np.nansum(stichproben[mit_tagen], axis=1) / gueltige[mit_tagen]
    return np.quantile(mittel, (0.025, 0.975)).tolist()


def auswerten(tage, regel):
    """Werte alle regulären Entwicklungssitzungen in chronologischer Reihenfolge aus.

    Das tägliche Netto ist auf das gesamte vorgesehene Notional bezogen. Das
    Netto je Trade bezieht sich auf den einzelnen Slot. Ausstiegsfehler zählen
    auch an Tagen, die im paarweisen Nettovergleich fehlen.
    """
    p = regel.parameter
    tage = list(tage)
    status = Counter(tag["status"] for tag in tage)
    paare = [tag for tag in tage if tag["status"] == "ausgewertet"]
    abdeckung = len(paare) / len(tage) if tage else 0.0
    arme = {}
    for name in ARME:
        slotstatus = Counter(slot["status"] for tag in tage
                             for slot in tag.get("arme", {}).get(name, {}).values())
        ausstiege_fehlen = slotstatus["ausstiegsquote_fehlt"]
        einstiege = slotstatus["trade"] + ausstiege_fehlen
        trades = [slot["netto_bp"] for tag in paare
                  for slot in tag["arme"][name].values() if slot["status"] == "trade"]
        arme[name] = {
            "trades": len(trades),
            "moegliche_einstiege": einstiege,
            "fehlende_ausstiege": ausstiege_fehlen,
            "anteil_fehlende_ausstiege": ausstiege_fehlen / einstiege if einstiege else 0.0,
            "slotstatus": dict(slotstatus),
            "netto_bp": _mittel([tag["netto"][name]["netto_bp"] for tag in paare]),
            "stress_bp": _mittel([tag["netto"][name]["stress_bp"] for tag in paare]),
            "netto_bp_trade": _mittel(trades),
        }

    differenzen = np.array([
        tag["netto"]["strategie"]["netto_bp"] - tag["netto"]["vergleich"]["netto_bp"]
        if tag["status"] == "ausgewertet" else np.nan for tag in tage
    ], dtype=float)
    intervall = (_intervall(differenzen, p["bootstrap_block"], p["bootstrap_wiederholungen"], p["seed"])
                 if paare else None)
    strategie, vergleich = (arme[name] for name in ARME)
    stress_vorteil = strategie["stress_bp"] - vergleich["stress_bp"] if paare else None
    datenkriterien = {
        "mindestabdeckung": abdeckung >= p["min_sitzungsabdeckung"],
        "mindesttrades": strategie["trades"] >= p["min_trades"],
        "ausstiegsabdeckung_strategie": strategie["anteil_fehlende_ausstiege"] <= p["max_fehlende_ausstiege"],
        "ausstiegsabdeckung_vergleich": vergleich["anteil_fehlende_ausstiege"] <= p["max_fehlende_ausstiege"],
        "unsicherheitsintervall_verfuegbar": intervall is not None,
    }
    kriterien = {
        "netto_gegen_cash": bool(paare and strategie["netto_bp"] > 0),
        "untergrenze_gegen_vergleich": bool(intervall is not None and intervall[0] > 0),
        "kostenstress_gegen_cash": bool(paare and strategie["stress_bp"] > 0),
        "kostenstress_gegen_vergleich": bool(stress_vorteil is not None and stress_vorteil > 0),
        "wirtschaftliche_schwelle": (strategie["netto_bp_trade"] is not None
                                      and strategie["netto_bp_trade"] >= p["min_netto_bp_trade"]),
    }
    urteil = "offen · Daten- oder Stichprobengrenze"
    if all(datenkriterien.values()):
        urteil = "bestanden · Entwicklung" if all(kriterien.values()) else "nicht bestanden · Entwicklung"
    return {
        "sitzungen": len(tage),
        "ausgewertet": len(paare),
        "abdeckung": abdeckung,
        "sitzungsstatus": dict(status),
        "arme": arme,
        "vorteil_bp": float(np.nanmean(differenzen)) if paare else None,
        "stress_vorteil_bp": stress_vorteil,
        "vorteil_intervall_95_bp": intervall,
        "datenkriterien": datenkriterien,
        "kriterien": kriterien,
        "urteil": urteil,
    }
