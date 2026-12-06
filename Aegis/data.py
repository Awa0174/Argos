"""Bindet validierte Markt-Partitionen und Argos-Code an einen Prüfauftrag."""

import datetime as dt
import io
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .protocol import date_window, digest, fingerprint, utc


ROOT = Path(__file__).resolve().parents[1]
PRICES = ["Open", "High", "Low", "Close"]


def source_bytes(path):
    """Quelltext mit einheitlichen Zeilenenden. Windows speichert oft CRLF, das Repo LF: derselbe Code
    soll auf beiden Rechnern denselben Fingerabdruck ergeben."""
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


def code_version(method):
    names = ["validierung.py", "regeln.py"]
    if method == "trendkorb":
        names.append("trendkorb.py")
    return fingerprint({name: digest(source_bytes(ROOT / name)) for name in names})


def execution_version():
    names = ["paper_trading_mt5.py", "auftragsbuch.py", "risiko.py", "regeln.py", "validierung.py"]
    return fingerprint({name: digest(source_bytes(ROOT / name)) for name in names})


def engine_version():
    return fingerprint({p.name: digest(source_bytes(p)) for p in sorted(Path(__file__).parent.glob("*.py"))})


@dataclass(frozen=True)
class Market:
    data: dict[str, pd.DataFrame]
    sessions: pd.DatetimeIndex
    sha256: str


def _read(path, sha):
    body = Path(path).read_bytes()
    if digest(body) != sha:
        raise ValueError("Artefakt weicht vom registrierten SHA-256-Wert ab")
    return body


def _dates(values):
    days = pd.to_datetime(values, format="%Y-%m-%d", errors="raise")
    if list(days.dt.strftime("%Y-%m-%d")) != list(values):
        raise ValueError("Ungültiges Sitzungsdatum")
    return days


def read_calendar(path, sha, market):
    table = pd.read_csv(io.BytesIO(_read(path, sha)), dtype=str, keep_default_na=False)
    if list(table.columns) not in (["session"], ["session", "open", "close"]):
        raise ValueError("Kalender benötigt session und optional lokale open/close-Zeiten")
    days = pd.DatetimeIndex(_dates(table["session"]))
    if not days.is_unique or not days.is_monotonic_increasing:
        raise ValueError("Kalender muss geordnete eindeutige Sitzungen enthalten")
    zone = ZoneInfo(market["timezone"])
    result = {}
    for row in table.to_dict(orient="records"):
        day = dt.date.fromisoformat(row["session"])
        start, end = [dt.time.fromisoformat(row.get(event, market[event])) for event in ("open", "close")]
        if start.tzinfo or end.tzinfo or start >= end:
            raise ValueError("Kalenderzeiten müssen lokal sein und Open muss vor Close liegen")
        result[row["session"]] = [dt.datetime.combine(day, start, zone), dt.datetime.combine(day, end, zone)]
    return result


def market_data(protocol, mode, prices, calendar):
    if mode not in ("development", "holdout"):
        raise ValueError("Unbekannte Datenpartition")
    if Path(prices).resolve() == Path(calendar).resolve():
        raise ValueError("Kalender und Marktpartition benötigen getrennte Dateien")
    specs = protocol["data"]
    sha = specs[f"{mode}_sha256"]
    hours = read_calendar(calendar, specs["calendar_sha256"], protocol["market"])
    all_days = pd.DatetimeIndex(hours)
    start, end = map(pd.Timestamp, date_window(protocol["windows"][mode]))
    sessions = all_days[(all_days >= start) & (all_days < end)]
    table = pd.read_csv(io.BytesIO(_read(prices, sha)), dtype={"session": str, "symbol": str, "available_at": str})
    if set(table.columns) != {"session", "symbol", "available_at", *PRICES} or len(sessions) < 2:
        raise ValueError("Unerwartete OHLC-Spalten oder fehlende Kalendersitzungen")
    table["session"] = _dates(table["session"])
    symbols = protocol["strategy"]["symbols"]
    if set(table["symbol"]) != set(symbols) or table.duplicated(["symbol", "session"]).any():
        raise ValueError("Unerwartete Instrumente oder doppelte Marktzeilen")
    values = table[PRICES].apply(pd.to_numeric, errors="raise")
    if (not np.isfinite(values.to_numpy()).all() or (values <= 0).any().any()
            or (values["Low"] > values[["Open", "Close"]].min(axis=1)).any()
            or (values["High"] < values[["Open", "Close"]].max(axis=1)).any()):
        raise ValueError("Fehlende, negative oder inkonsistente OHLC-Kurse")
    fills = {
        day: (hours[day.date().isoformat()][1],
              hours[all_days[i + 1].date().isoformat()][0] if i + 1 < len(all_days) else None)
        for i, day in enumerate(all_days) if start <= day < end
    }
    for day, timestamp in zip(table["session"], table["available_at"]):
        if day not in fills or not isinstance(timestamp, str):
            raise ValueError("Marktzeile ist außerhalb der Partition oder hat keinen Zeitstand")
        close, next_open = fills[day]
        seen = utc(timestamp)
        if seen < close or (next_open is not None and seen >= next_open):
            raise ValueError("Schlusskurs war zum vorgesehenen Handel nicht rechtzeitig bekannt")
    table[PRICES] = values
    frames = {}
    for symbol in symbols:
        frame = table.loc[table["symbol"] == symbol].set_index("session")[PRICES].astype(float)
        if not frame.index.equals(sessions):
            raise ValueError(f"Sitzungen für {symbol} fehlen, sind ungeordnet oder liegen außerhalb des Manifests")
        frames[symbol] = frame
    return Market(frames, sessions, sha)


def partition_file(root: Path, sha: str):
    """Akzeptiert ausschließlich den registrierten Inhalt unter dem eigenen Partitionsverzeichnis."""
    expected = root / f"{sha}.csv"
    if expected.is_symlink() or expected.resolve().parent != root.resolve():
        raise ValueError("Marktpartition muss als reguläre Datei im Partitionsverzeichnis liegen")
    return expected
