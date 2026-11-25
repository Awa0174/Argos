"""Gemeinsamer Signalkern für Replay und Schattenbetrieb."""
from intraday.studie import REFERENZALTER, referenzquote


def entscheidung(ticks, vortagsschluss, signalzeit):
    """True für Long, False für Cash, None wenn ein Referenzquote fehlt."""
    alt = referenzquote(ticks, vortagsschluss, REFERENZALTER)
    neu = referenzquote(ticks, signalzeit, REFERENZALTER)
    if alt is None or neu is None:
        return None
    return bool(neu.bid + neu.ask > alt.bid + alt.ask)
