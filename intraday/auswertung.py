"""Gepaarte Ergebnisübersicht für den Intraday-Replay."""
import numpy as np


def auswerten(tage, *, blocklaenge, wiederholungen, seed):
    """Berichtet Effekte. Bestehensgrenzen gehören in die Regelregistrierung."""
    if blocklaenge < 1 or wiederholungen < 1:
        raise ValueError("Blocklänge und Anzahl der Wiederholungen müssen positiv sein.")
    if tage.empty:
        return {"sitzungen": 0, "ausgewertet": 0, "fehlende_ausstiege": 0}
    maske = tage.status.eq("ausgewertet")
    bericht = {"sitzungen": len(tage), "ausgewertet": int(maske.sum()),
               "fehlende_ausstiege": int(tage.status.str.contains("Ausstiegsquote").sum())}
    if not maske.any():
        return bericht
    ergebnis = tage.loc[maske]
    strategie = ergebnis.strategie_bp.to_numpy(float)
    long = ergebnis.taeglich_long_bp.to_numpy(float)
    differenz = tage.strategie_bp.to_numpy(float) - tage.taeglich_long_bp.to_numpy(float)
    rng = np.random.default_rng(seed)
    bericht.update(
        trades=int(ergebnis.signal_long.sum()),
        netto_bp=float(strategie.mean()),
        netto_long_bp=float(long.mean()),
        vorteil_bp=float((strategie - long).mean()),
        stress_bp=float(ergebnis.strategie_stress_bp.mean()),
        stress_vorteil_bp=float((ergebnis.strategie_stress_bp - ergebnis.taeglich_long_stress_bp).mean()),
    )
    if len(differenz) >= 2 * blocklaenge:
        intervalle = []
        anzahl = (len(differenz) + blocklaenge - 1) // blocklaenge
        offsets = np.arange(blocklaenge)
        for _ in range(wiederholungen):
            start = rng.integers(0, len(differenz) - blocklaenge + 1, size=anzahl)
            probe = differenz[(start[:, None] + offsets).ravel()[:len(differenz)]]
            probe = probe[np.isfinite(probe)]
            if len(probe):
                intervalle.append(float(probe.mean()))
        if intervalle:
            bericht["vorteil_intervall_95_bp"] = np.quantile(intervalle, [.025, .975]).tolist()
    # Kalenderwochen beibehalten. Je Block zieht jede Variante genauso viele
    # Handelstage wie das Momentum-Signal an auswertbaren Tagen gewählt hat.
    wochen = ergebnis.sitzung.map(lambda tag: (tag.toordinal() - 1) // 7)
    zufall = np.zeros(wiederholungen)
    for _, woche in ergebnis.groupby(wochen):
        werte = woche.taeglich_long_bp.to_numpy(float)
        trades = int(woche.signal_long.sum())
        if trades == len(werte):
            zufall += werte.sum()
        elif trades:
            for i in range(wiederholungen):
                zufall[i] += rng.choice(werte, trades, replace=False).sum()
    zufall /= len(ergebnis)
    bericht["zufall_netto_bp"] = float(zufall.mean())
    bericht["vorteil_gegen_zufall_bp"] = float(strategie.mean() - zufall.mean())
    return bericht
