"""Tests fuer 84 LLM Event Extraction. Ohne Internet: Claude wird durch einen Ersatz simuliert."""
import json
import tempfile
import unittest
from types import SimpleNamespace

import pandas as pd

from modelle import ereignisse as er
from modelle import llm


class ErsatzClient:
    """Verhaelt sich wie anthropic.Anthropic() fuer client.beta.messages.create(...)."""

    def __init__(self, antwort: dict, stop_reason: str = "end_turn"):
        self.antwort = antwort
        self.stop_reason = stop_reason
        self.aufrufe = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.aufrufe.append(kw)
        return SimpleNamespace(stop_reason=self.stop_reason, stop_details=None,
                               content=[SimpleNamespace(type="text", text=json.dumps(self.antwort))])


MELDUNG = er.Meldung(
    "m1", "Die US-Notenbank Fed hat den Leitzins um 0,25 Prozentpunkte angehoben. "
          "Fed-Chef Powell sprach von anhaltendem Preisdruck. Der Goldpreis gab nach.",
    "2026-03-18 18:00", titel="Fed erhoeht Zinsen", quelle="Testagentur")


class TestRegelExtraktor(unittest.TestCase):
    def test_zinsentscheid(self):
        e = er.RegelExtraktor().extrahiere(MELDUNG)
        typen = {x.typ for x in e}
        self.assertIn("zinspolitik", typen)
        zins = next(x for x in e if x.typ == "zinspolitik")
        self.assertEqual(zins.tendenz, 1)
        self.assertEqual(zins.zahlen[0]["wert"], 0.25)
        self.assertTrue(llm.zitat_vorhanden(zins.zitat, MELDUNG.text))
        self.assertEqual(zins.verfuegbar, pd.Timestamp("2026-03-18 18:00", tz="UTC"))

    def test_nichts_relevantes(self):
        m = er.Meldung("m2", "Das Wetter war schoen und die Kinder spielten im Park.", "2026-01-01")
        self.assertEqual(er.RegelExtraktor().extrahiere(m), [])


class TestClaudeExtraktor(unittest.TestCase):
    def test_erfundenes_zitat_wird_verworfen(self):
        antwort = {"ereignisse": [
            {"typ": "zinspolitik", "beschreibung": "Fed hebt Leitzins um 25 Bp an",
             "zitat": "hat den Leitzins um 0,25 Prozentpunkte angehoben", "akteure": ["Fed"],
             "zahlen": [{"groesse": "Leitzins", "wert": 0.25, "einheit": "Prozentpunkte"}],
             "tendenz": 1, "sicherheit": 0.95},
            {"typ": "konflikt", "beschreibung": "erfunden", "zitat": "Raketen schlugen in Teheran ein",
             "akteure": [], "zahlen": [], "tendenz": 1, "sicherheit": 0.9},
        ]}
        c = ErsatzClient(antwort)
        with tempfile.TemporaryDirectory() as d:
            x = er.ClaudeExtraktor(c, cache=d)
            e = x.extrahiere(MELDUNG)
            self.assertEqual([z.typ for z in e], ["zinspolitik"])
            self.assertEqual(len(x.verworfen), 1)
            self.assertEqual(e[0].verfuegbar, MELDUNG.veroeffentlicht)       # Zeit von der Quelle, nicht vom LLM
            # Anfrage korrekt aufgebaut
            kw = c.aufrufe[0]
            self.assertEqual(kw["model"], "claude-opus-5-5")
            self.assertEqual(kw["output_config"]["format"]["type"], "json_schema")
            self.assertNotIn("thinking", kw)
            # zweiter Aufruf kommt aus dem Cache
            x.extrahiere(MELDUNG)
            self.assertEqual(len(c.aufrufe), 1)

    def test_ablehnung(self):
        c = ErsatzClient({"ereignisse": []}, stop_reason="refusal")
        with self.assertRaises(llm.LLMFehler):
            er.ClaudeExtraktor(c, cache=None).extrahiere(MELDUNG)

    def test_ohne_schluessel_klare_meldung(self):
        import os
        alt = {k: os.environ.pop(k, None) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        try:
            with self.assertRaises(llm.LLMFehler):
                llm.client_aus_umgebung()
        finally:
            for k, v in alt.items():
                if v is not None:
                    os.environ[k] = v


class TestMerkmale(unittest.TestCase):
    def test_zeitliche_zuordnung(self):
        tage = pd.bdate_range("2026-03-16", periods=5)          # Mo bis Fr
        zeit = pd.Series(pd.to_datetime(["2026-03-17 14:00", "2026-03-17 22:00", "2026-03-20 23:00"], utc=True))
        t = er.handelstag_fuer(zeit, tage)
        self.assertEqual(list(t.dt.day.fillna(0).astype(int)), [17, 18, 0])   # Fr nach Schluss -> kein Tag mehr

    def test_merkmale(self):
        tage = pd.bdate_range("2026-03-16", periods=10)
        tab = er.extrahiere_alle([MELDUNG], er.RegelExtraktor())
        m = er.ereignis_merkmale(tab, tage, fenster=3)
        self.assertEqual(m.loc["2026-03-17", "zinspolitik_anzahl"], 0)
        self.assertEqual(m.loc["2026-03-18", "zinspolitik_anzahl"], 1)
        self.assertEqual(m.loc["2026-03-20", "zinspolitik_anzahl"], 1)
        self.assertEqual(m.loc["2026-03-23", "zinspolitik_anzahl"], 0)
        q = er.ereignis_quelle(tab)
        self.assertEqual(q.gruppe, "E Nachrichten")


if __name__ == "__main__":
    unittest.main()
