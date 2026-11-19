"""
Gemeinsamer Zugang zur Claude-API fuer die Ideen 84 und 85.

Regeln:
  - Der Schluessel kommt NUR aus der Umgebungsvariable ANTHROPIC_API_KEY (oder einem
    'ant auth login'-Profil). Nie in eine Datei, nie ins Repo.
  - Antworten kommen als JSON nach festem Schema (Structured Outputs), damit kein
    Freitext geparst werden muss.
  - Jede Antwort wird zwischengespeichert (Ordner llm_cache/, steht in .gitignore).
    Gleiche Frage = keine zweite Rechnung.
  - Das Paket 'anthropic' ist optional: ohne es laufen alle Regel-Varianten weiter.
      python -m pip install anthropic

Standardmodell: claude-opus-5-5. Bei einer Ablehnung (stop_reason 'refusal') springt
serverseitig automatisch ein Ersatzmodell ein (fallbacks='default').
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

MODELL = "claude-opus-5-5"
CACHE_ORDNER = Path("llm_cache")


class LLMFehler(RuntimeError):
    pass


def client_aus_umgebung():
    """Anthropic-Client. Fehlermeldung auf Deutsch, wenn Paket oder Schluessel fehlen."""
    try:
        import anthropic
    except ImportError as e:
        raise LLMFehler("Paket 'anthropic' fehlt: python -m pip install anthropic") from e
    if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        # Ein 'ant auth login'-Profil wuerde auch funktionieren; wir verlangen aber bewusst
        # eine sichtbare Einstellung, damit nie versehentlich Kosten entstehen.
        raise LLMFehler("Umgebungsvariable ANTHROPIC_API_KEY ist nicht gesetzt. In PowerShell:\n"
                        '  $env:ANTHROPIC_API_KEY = "..."   (nur fuer dieses Fenster)')
    return anthropic.Anthropic()


def json_anfrage(client, system: str, inhalt: str, schema: dict, modell: str = MODELL,
                 effort: str = "medium", max_tokens: int = 16000,
                 cache: Path | None = CACHE_ORDNER) -> dict:
    """Eine Anfrage, Antwort als dict nach 'schema'. Mit Datei-Cache (Schluessel = Hash
    aus Modell, System, Inhalt, Schema)."""
    schluessel = hashlib.sha256(json.dumps([modell, system, inhalt, schema, effort],
                                           sort_keys=True).encode()).hexdigest()[:24]
    datei = None
    if cache is not None:
        datei = Path(cache) / f"{schluessel}.json"
        if datei.exists():
            return json.loads(datei.read_text(encoding="utf-8"))
    antwort = client.beta.messages.create(
        model=modell,
        max_tokens=max_tokens,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        system=system,
        messages=[{"role": "user", "content": inhalt}],
    )
    if antwort.stop_reason == "refusal":
        raise LLMFehler(f"Anfrage abgelehnt: {getattr(antwort, 'stop_details', None)}")
    if antwort.stop_reason == "max_tokens":
        raise LLMFehler("Antwort abgeschnitten (max_tokens) - Text kuerzer aufteilen")
    text = next((b.text for b in antwort.content if b.type == "text"), None)
    if text is None:
        raise LLMFehler("Antwort ohne Text")
    daten = json.loads(text)
    if datei is not None:
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    return daten


def normalisiere(text: str) -> str:
    """Fuer Zitat-Vergleiche: Leerraum zusammenfassen, typografische Zeichen vereinheitlichen."""
    ersatz = {"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'",
              "–": "-", "—": "-", " ": " "}
    for a, b in ersatz.items():
        text = text.replace(a, b)
    return " ".join(text.split()).lower()


def zitat_vorhanden(zitat: str, quelle: str, min_laenge: int = 12) -> bool:
    """Steht das Zitat WOERTLICH (bis auf Leerraum/Anfuehrungszeichen) in der Quelle?
    Zu kurze 'Zitate' (z. B. 'Fed') beweisen nichts und gelten als nicht belegt."""
    z = normalisiere(zitat)
    return len(z) >= min_laenge and z in normalisiere(quelle)
