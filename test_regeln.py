"""
Tests fuer die Regel-Zentrale (regeln.py) und die Pruefung (regeln_pruefen.py), ohne Internet.
Start:  python -m unittest test_regeln.py -v
"""
import contextlib
import dataclasses
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import laufzettel as lz
import regeln as rg
import regeln_pruefen as rp
import validierung as v
from backtest_mit_risiko import demo_daten

_PROJEKT_ORDNER = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO
_ORDNER_AUF_ZEIT = tempfile.TemporaryDirectory()


def setUpModule():
    """Kein Test hier schaut in den echten Projektordner. Dort liegen auf dem Laptop die echte Freigabe-Liste, der
    Holdout-Tresor, das Versuchsbuch und eigene Dateien wie konsens.csv (Fund der Gegenpruefung vom 22.11.2026:
    ein Test haette den echten Holdout oeffnen koennen, vier lasen konsens.csv). Wer einen eigenen Ordner braucht,
    stellt ihn wie bisher selbst ein und danach zurueck."""
    ordner = Path(_ORDNER_AUF_ZEIT.name)
    rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = ordner, ordner / "regeln_freigabe.json", \
        ordner / "regeln_freigabe_demo.json"


def tearDownModule():
    rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = _PROJEKT_ORDNER
    _ORDNER_AUF_ZEIT.cleanup()


def stimme(regel, mt5, frei, gewicht, fehler=""):
    return {"regel": regel, "bereich": "Test", "ziel": "X", "mt5": mt5, "freigegeben": frei,
            "gewicht": gewicht, "datum": pd.Timestamp("2026-11-19"), "fehler": fehler}


class TestEntscheiden(unittest.TestCase):
    def test_ohne_freigegebene_regel_nicht_investiert(self):
        e = rg.entscheiden([stimme("a", "XAUUSD", False, 1.0)], ["XAUUSD"])["XAUUSD"]
        self.assertIs(e.investiert, False)
        self.assertIn("keine freigegebene Regel", e.text)

    def test_schattenregeln_zaehlen_nicht(self):
        st = [stimme("frei", "XAUUSD", True, 0.0), stimme("schatten1", "XAUUSD", False, 1.0),
              stimme("schatten2", "XAUUSD", False, 1.0)]
        e = rg.entscheiden(st, ["XAUUSD"])["XAUUSD"]
        self.assertIs(e.investiert, False)
        self.assertEqual(e.regeln, ["frei"])

    def test_mehrheit_der_freigegebenen(self):
        st = [stimme("a", "US500", True, 1.0), stimme("b", "US500", True, 1.0), stimme("c", "US500", True, 0.0)]
        self.assertIs(rg.entscheiden(st, ["US500"])["US500"].investiert, True)
        st[1]["gewicht"] = 0.0
        self.assertIs(rg.entscheiden(st, ["US500"])["US500"].investiert, False)

    def test_mehrheit_zaehlt_nicht_das_mittel_der_gewichte(self):
        def urteil(*gewichte):
            st = [stimme(f"r{i}", "XAUUSD", True, g) for i, g in enumerate(gewichte)]
            return rg.entscheiden(st, ["XAUUSD"])["XAUUSD"]
        # Eine Regel ganz drin, eine fast ganz draussen (Paket mit einem von sieben Signalen):
        # Mittel 0,57, aber nur 1 von 2 sagt investiert -> keine Mehrheit
        e = urteil(1 / 7, 1.0)
        self.assertIs(e.investiert, False)
        self.assertIn("1 von 2", e.text)
        self.assertIs(urteil(0.4, 0.4, 1.0).investiert, False)      # Mittel 0,60, aber nur 1 von 3
        self.assertIs(urteil(0.0, 1.0).investiert, False)           # Gleichstand heisst nicht investiert
        self.assertIs(urteil(0.6, 0.6, 0.0).investiert, True)       # Mittel 0,40, aber 2 von 3
        self.assertIs(urteil(4 / 7).investiert, True)               # eine Regel allein: ab halb belegt

    def test_veraltete_daten_heisst_unklar(self):
        st = [stimme("a", "US500", True, 1.0, fehler="Daten veraltet")]
        self.assertIsNone(rg.entscheiden(st, ["US500"])["US500"].investiert)

    def test_andere_symbole_stoeren_nicht(self):
        st = [stimme("a", "US500", True, 1.0), stimme("b", None, True, 0.0)]
        self.assertIs(rg.entscheiden(st, ["US500"])["US500"].investiert, True)


class TestAusfall(unittest.TestCase):
    """Faellt abends eine Datenquelle aus, fehlen ihre Regeln in den Stimmen. Das muss "unklar"
    heissen (nichts tun), nicht "keine freigegebene Regel" (verkaufen)."""

    def setUp(self):
        self.uebung = set(rg.UEBUNGSREGELN)
        rg.UEBUNGSREGELN.clear()
        eintrag = {"freigegeben": True, "ziel": "SPY", "mt5": "US500", "handelbar": True}
        self.freigabe = {"regeln": {"gut": eintrag,
                                    "schatten": {**eintrag, "freigegeben": False, "ziel": "GLD", "mt5": "XAUUSD"}}}

    def tearDown(self):
        rg.UEBUNGSREGELN.clear()
        rg.UEBUNGSREGELN.update(self.uebung)

    def test_fehlende_freigegebene_regel_heisst_unklar(self):
        erwartet = rg.erwartete_regeln(self.freigabe)
        self.assertEqual(erwartet, {"US500": ["gut"]})
        # Quelle laedt: ganz normal abstimmen
        da = rg.entscheiden([stimme("gut", "US500", True, 1.0)], ["US500"], erwartet)["US500"]
        self.assertIs(da.investiert, True)
        # Quelle faellt aus: keine Stimme von "gut" -> unklar, und der Text nennt die Regel
        weg = rg.entscheiden([], ["US500", "XAUUSD"], erwartet)
        self.assertIsNone(weg["US500"].investiert)
        self.assertIn("gut", weg["US500"].text)
        self.assertIn("nicht geladen", weg["US500"].text)
        # Fuer Gold war nie eine Regel freigegeben: Dort bleibt es bei "nicht investiert"
        self.assertIs(weg["XAUUSD"].investiert, False)

    def test_eine_von_zwei_regeln_fehlt_heisst_auch_unklar(self):
        self.freigabe["regeln"]["zweite"] = dict(self.freigabe["regeln"]["gut"])
        e = rg.entscheiden([stimme("gut", "US500", True, 0.0)], ["US500"], rg.erwartete_regeln(self.freigabe))["US500"]
        self.assertIsNone(e.investiert)              # "gut" sagt raus, aber "zweite" fehlt: lieber nichts tun
        self.assertIn("zweite", e.text)

    def test_fehlende_uebungsregel_heisst_unklar(self):
        rg.UEBUNGSREGELN.add("SMA 200 (SPY)")
        self.freigabe["regeln"]["SMA 200 (SPY)"] = {**self.freigabe["regeln"]["gut"], "freigegeben": False}
        erwartet = rg.erwartete_regeln(self.freigabe)
        self.assertEqual(erwartet["US500"], ["gut", "SMA 200 (SPY)"])
        self.assertEqual(erwartet.nur_uebung, {"SMA 200 (SPY)"})
        # Fuer US500 gibt es die bestandene Regel "gut": Sie entscheidet allein, die fehlende
        # Uebungsregel stoert nicht
        gut = rg.entscheiden([stimme("gut", "US500", True, 1.0)], ["US500"], erwartet)["US500"]
        self.assertIs(gut.investiert, True)
        # Ohne bestandene Regel fuer das Symbol entscheidet die Uebungsregel. Fehlt sie: unklar
        del self.freigabe["regeln"]["gut"]
        erwartet = rg.erwartete_regeln(self.freigabe)
        self.assertIsNone(rg.entscheiden([], ["US500"], erwartet)["US500"].investiert)
        # Gibt es noch gar keine Freigabe-Liste, ist das Symbol der Uebungsregel unbekannt:
        # Fehlt sie dann, ist vorsichtshalber jedes Symbol unklar
        erwartet = rg.erwartete_regeln({})
        self.assertEqual(erwartet, {None: ["SMA 200 (SPY)"]})
        alle = rg.entscheiden([], ["US500", "XAUUSD"], erwartet)
        self.assertEqual([e.investiert for e in alle.values()], [None, None])
        da = rg.entscheiden([{**stimme("SMA 200 (SPY)", "US500", True, 1.0), "uebung": True}], ["US500"], erwartet)
        self.assertIs(da["US500"].investiert, True)

    def test_korb_wird_je_markt_erwartet_aber_nur_wenn_handelbar(self):
        korb = {"freigegeben": True, "ziel": "SPY", "mt5": "US500", "handelbar": True, "maerkte": ["SPY", "GLD", "XYZ"]}
        self.assertEqual(rg.erwartete_regeln({"regeln": {"Korb": korb}}), {"US500": ["Korb"], "XAUUSD": ["Korb"]})
        self.assertEqual(rg.erwartete_regeln({"regeln": {"Korb": {**korb, "handelbar": False}}}), {})

    def test_ohne_abgleich_bleibt_alles_wie_bisher(self):
        self.assertIs(rg.entscheiden([], ["US500"])["US500"].investiert, False)


class TestStimmen(unittest.TestCase):
    def setUp(self):
        kurse = demo_daten(["GLD"], "2015-01-01", tage=800, seed=2)
        self.regel = rg.Regel("SMA 200 (GLD)", "Grundregel", "GLD", v.sma_strategie,
                              v.parameter_gitter(sma=[150, 200]), {"sma": 200}, kurse)
        self.heute = kurse["GLD"].index[-1]

    def test_freigegebene_regel_nutzt_gepruefte_parameter(self):
        freigabe = {"regeln": {"SMA 200 (GLD)": {"freigegeben": True, "params": {"sma": 150}}}}
        z = rg.stimmen_heute([self.regel], freigabe, heute=self.heute)[0]
        self.assertTrue(z["freigegeben"])
        self.assertEqual(z["params"], {"sma": 150})
        self.assertIn(z["gewicht"], (0.0, 1.0))
        self.assertEqual(z["mt5"], "XAUUSD")

    def test_nicht_freigegeben_nutzt_standard(self):
        z = rg.stimmen_heute([self.regel], {}, heute=self.heute)[0]
        self.assertFalse(z["freigegeben"])
        self.assertEqual(z["params"], {"sma": 200})

    def test_alte_daten_werden_erkannt(self):
        z = rg.stimmen_heute([self.regel], {}, heute=self.heute + pd.Timedelta(days=30))[0]
        self.assertIn("veraltet", z["fehler"])

    def selten(self, daten, params):
        """Entscheidet nur an jedem 15. Handelstag neu, dazwischen Luecken: Die letzte Entscheidung gilt weiter."""
        g = v.sma_strategie({"GLD": daten["GLD"]}, {"sma": 200})
        return g.where(pd.Series(range(len(g)), index=g.index) % 15 == 0)

    def test_regel_mit_langen_pausen_gilt_abends_nicht_als_veraltet(self):
        """Fund der dritten Gegenpruefung: Im Backtest gilt eine Luecke als "die letzte Entscheidung bleibt".
        Der Abendlauf nahm aber den Tag der letzten ENTSCHEIDUNG als Stand der Daten: Eine Regel, die seltener
        als alle fuenf Tage entscheidet, haette er an den meisten Abenden als veraltet behandelt."""
        kurse = self.regel.daten
        regel = rg.Regel("Selten (GLD)", "Grundregel", "GLD", self.selten, [{}], {}, kurse)
        roh = self.selten(kurse, {})
        self.assertTrue(pd.isna(roh["GLD"].iloc[-1]))                    # Vorbedingung: heute keine neue Entscheidung
        letzte = roh["GLD"].dropna()
        self.assertGreater((self.heute - letzte.index[-1]).days, rg.MAX_DATEN_ALTER_TAGE)
        z = rg.stimmen_heute([regel], {}, heute=self.heute)[0]
        self.assertEqual(z["fehler"], "")
        self.assertEqual(z["gewicht"], float(letzte.iloc[-1]))           # die letzte Entscheidung gilt weiter ...
        self.assertEqual(z["gewicht"], float(v.gewichte_fuellen(roh)["GLD"].iloc[-1]))   # ... wie im Backtest
        self.assertEqual(z["datum"], self.heute)                         # Stand der Daten, nicht Tag der Entscheidung
        # Sind die KURSE alt, ist die Stimme veraltet - egal, wann die Regel zuletzt entschieden hat
        z = rg.stimmen_heute([regel], {}, heute=self.heute + pd.Timedelta(days=30))[0]
        self.assertIn("Daten veraltet", z["fehler"])

    def test_regel_die_noch_nie_entschieden_hat_stimmt_nicht_ab(self):
        nie = rg.Regel("Nie (GLD)", "Grundregel", "GLD", lambda d, q: v.sma_strategie(d, {"sma": 200}) * np.nan,
                       [{}], {}, self.regel.daten)
        z = rg.stimmen_heute([nie], {}, heute=self.heute)[0]
        self.assertIsNone(z["gewicht"])
        self.assertIn("noch nie etwas entschieden", z["fehler"])

    def test_markt_ohne_frischen_kurs_ist_veraltet_auch_wenn_der_kalender_weiterlaeuft(self):
        """Zwei Maerkte auf einem gemeinsamen Kalender: Fuer den einen kommen seit Wochen keine Kurse mehr.
        Seine Zeile ist veraltet, die des anderen nicht."""
        kurse = demo_daten(["GLD", "SPY"], "2015-01-01", tage=800, seed=2)
        kurse["SPY"] = kurse["SPY"].iloc[:-20]
        heute = kurse["GLD"].index[-1]

        def beide(daten, params):
            return pd.DataFrame({m: 0.5 for m in ("GLD", "SPY")}, index=daten["GLD"].index)
        korb = rg.Regel("Zwei", "Trend-Korb", "GLD", beide, [{}], {}, kurse, ziele=("GLD", "SPY"), voll=0.5)
        gld, spy = rg.stimmen_heute([korb], {}, heute=heute)
        self.assertEqual((gld["fehler"], gld["datum"]), ("", heute))
        self.assertIn("Daten veraltet", spy["fehler"])
        self.assertEqual(spy["datum"], kurse["SPY"].index[-1])

    def test_stehengebliebener_hilfskurs_heisst_keine_stimme(self):
        """Ein Kurs, den die Regel nur liest (hier der Dollar fuer ein Gold-Signal), bekommt keine neuen Tage
        mehr. Frueher fiel das nur auf, wenn die Regel daraufhin zufaellig Luecken ausgab."""
        kurse = demo_daten(["GLD", "DX-Y.NYB"], "2015-01-01", tage=800, seed=2)
        heute = kurse["GLD"].index[-1]

        def gold_mit_dollar(daten, params):
            dollar = daten["DX-Y.NYB"]["Close"].reindex(daten["GLD"].index).ffill()     # friert still ein
            return pd.DataFrame({"GLD": (dollar < dollar.rolling(50).mean()).astype(float)})
        frisch = rg.Regel("Gold-Dollar", "Gold-Signale", "GLD", gold_mit_dollar, [{}], {}, kurse)
        self.assertEqual(rg.stimmen_heute([frisch], {}, heute=heute)[0]["fehler"], "")
        alt = dict(kurse)
        alt["DX-Y.NYB"] = kurse["DX-Y.NYB"].iloc[:-15]
        z = rg.stimmen_heute([rg.Regel("Gold-Dollar", "Gold-Signale", "GLD", gold_mit_dollar, [{}], {}, alt)],
                             {}, heute=heute)[0]
        self.assertIsNone(z["gewicht"])
        self.assertIn("Daten veraltet (DX-Y.NYB: letzter Wert", z["fehler"])
        # Luecken am Ende der Tabelle zaehlen nicht als Kurs (so sieht ein eingefrorener Wert nach lade_daten aus)
        luecke = dict(kurse)
        luecke["DX-Y.NYB"] = kurse["DX-Y.NYB"].copy()
        luecke["DX-Y.NYB"].iloc[-15:] = np.nan
        z = rg.stimmen_heute([rg.Regel("Gold-Dollar", "Gold-Signale", "GLD", gold_mit_dollar, [{}], {}, luecke)],
                             {}, heute=heute)[0]
        self.assertIn("Daten veraltet (DX-Y.NYB: am Ende fehlen Kurse (letzter Wert", z["fehler"])

    def test_aufgefuellter_nachbarkurs_mit_luecke_am_ende_gibt_keine_stimme(self):
        """Fund der kleinen Gegenpruefung: Der Lader der Gold-Signale fuellt einen fehlenden Nachbarkurs drei
        Handelstage lang mit dem letzten bekannten Wert, danach steht 'kein Wert'. Fehlten dem Dollar die
        letzten fuenf Handelstage, sah der letzte GEFUELLTE Tag frisch aus, das Signal 30 rechnete aus 'kein
        Wert' ein festes 'raus', und der Abendlauf haette eine offene Gold-Position verkauft."""
        import signale as sg
        daten = sg.demo_daten(tage=1400, seed=3)
        heute = daten[sg.GOLD].index[-1]
        strategie, _gitter, standard, _ohne = sg.katalog()["30 Cross-Asset"]
        frisch = rg.Regel("30 Cross-Asset", "Gold-Signale", sg.GOLD, strategie, [standard], standard, daten)
        z = rg.stimmen_heute([frisch], {}, heute=heute)[0]
        self.assertEqual((z["fehler"], z["gewicht"]), ("", 1.0))                 # Vorbedingung: mit allen Kursen "rein"
        # Dem Dollar fehlen die letzten fuenf Handelstage. Der Lader macht daraus: drei Tage aufgefuellt, zwei leer.
        gold = daten[sg.GOLD]
        luecke = dict(daten)
        luecke[sg.DOLLAR] = daten[sg.DOLLAR].iloc[:-5].reindex(gold.index).ffill(limit=3)    # wie signale.lade_daten
        self.assertEqual(int(luecke[sg.DOLLAR]["Close"].isna().sum()), 2)
        gefuellt = rg.letzter_kurs(luecke, sg.DOLLAR)
        self.assertLessEqual((heute - gefuellt).days, rg.MAX_DATEN_ALTER_TAGE)   # sieht nach dem Alter frisch aus
        self.assertEqual(float(strategie(luecke, standard)[sg.GOLD].iloc[-1]), 0.0)          # das stille "raus"
        regel = rg.Regel("30 Cross-Asset", "Gold-Signale", sg.GOLD, strategie, [standard], standard, luecke)
        z = rg.stimmen_heute([regel], {}, heute=heute)[0]
        self.assertIsNone(z["gewicht"])                          # keine Stimme: fuer den Abendlauf "unklar"
        self.assertEqual(z["fehler"], f"Daten veraltet ({sg.DOLLAR}: am Ende fehlen Kurse (letzter Wert "
                                      f"{gefuellt.date()}, Tabelle bis {heute.date()}))")
        liste = {"regeln": {"30 Cross-Asset": {"freigegeben": True, "ziel": sg.GOLD, "mt5": "XAUUSD",
                                               "handelbar": True, "params": standard}}}
        z = rg.stimmen_heute([regel], liste, heute=heute)[0]
        e = rg.entscheiden([z], ["XAUUSD"], rg.erwartete_regeln(liste))["XAUUSD"]
        self.assertIsNone(e.investiert)                          # unklar: nichts kaufen, nichts verkaufen
        # Eine kurze Luecke, die der Lader ganz fuellt, bleibt erlaubt (hoechstens drei Handelstage alt)
        kurz = dict(daten)
        kurz[sg.DOLLAR] = daten[sg.DOLLAR].iloc[:-3].reindex(gold.index).ffill(limit=3)
        self.assertEqual(rg.stimmen_heute([rg.Regel("30 Cross-Asset", "Gold-Signale", sg.GOLD, strategie,
                                                    [standard], standard, kurz)], {}, heute=heute)[0]["fehler"], "")

    def test_protokoll(self):
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "stimmen.csv"
            st = rg.stimmen_heute([self.regel], {}, heute=self.heute)
            rg.stimmen_protokollieren(st, datei)
            rg.stimmen_protokollieren(st, datei)
            self.assertEqual(len(datei.read_text(encoding="utf-8").strip().splitlines()), 3)


class TestZusatzdaten(unittest.TestCase):
    """Fund (mittel): Regeln mit Zusatzdaten (Makro-Zahlen, Konflikt-Index, Suchdaten) stimmten abends
    mit beliebig alten Zusatzdaten ab. Der Alters-Check sah nur den letzten KURStag, und der war frisch."""

    def setUp(self):
        self.kurse = demo_daten(["GLD"], "2015-01-01", tage=800, seed=2)
        self.heute = self.kurse["GLD"].index[-1]

    def regel(self, staende):
        return rg.Regel("31-35 Makro-Score", "Makro", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200},
                        self.kurse, staende=staende)

    def test_makro_mit_eingefrorenem_stand_sagt_etwas_anderes_und_niemand_merkt_es(self):
        """Nachgestellt wie im Fund: Die Makro-Daten enden 400 Tage vor dem letzten Kurstag. Ohne Stand
        stimmt die Regel ohne jede Warnung ab, mit Stand gibt sie keine Stimme mehr ab."""
        import io

        import makro_daten as md
        import makro_signale as ms
        import makro_starten as mst_start
        import makro_strategie as mst
        with contextlib.redirect_stdout(io.StringIO()):
            quellen, kurse = mst_start.lade(True, neu_laden=False)
        tage = kurse[mst_start.TICKER].index
        stand = tage[-1] - pd.Timedelta(days=400)
        konsens = ms.lade_konsens(rg.ORDNER / "konsens.csv")
        params = {"signal": "alle", "schwelle": 0.0}

        def regel_mit(q, staende):
            strategie = mst.baue_gold_strategie(mst.baue_merkmale(q, tage, konsens), mst_start.TICKER)
            return rg.Regel("31-35 Makro-Score", "Makro", mst_start.TICKER, strategie, mst_start.GITTER, params,
                            kurse, vorlauf=252, staende=staende)
        alt_q = {n: md.archiv_bis(q, stand) for n, q in quellen.items()}
        frisch, eingefroren = regel_mit(quellen, []), regel_mit(alt_q, [])
        seit = pd.DataFrame({"frisch": frisch.strategie(kurse, params)["GLD"],
                             "alt": eingefroren.strategie(kurse, params)["GLD"]}).loc[stand:]
        self.assertGreater(int((seit["frisch"] != seit["alt"]).sum()), 20)       # die Stimme waere oft anders
        z = rg.stimmen_heute([eingefroren], {}, heute=tage[-1])[0]
        self.assertEqual(z["fehler"], "")                                        # so war es: keine Warnung
        mit_stand = regel_mit(alt_q, [rg.DatenStand("Makro-Zahlen von FRED", stand, rg.MAX_DATEN_ALTER_TAGE)])
        z = rg.stimmen_heute([mit_stand], {}, heute=tage[-1])[0]
        self.assertIsNone(z["gewicht"])
        self.assertTrue(z["fehler"].startswith(rg.VERALTET))
        self.assertIn(f"Makro-Zahlen von FRED: Stand {stand:%d.%m.%Y}", z["fehler"])

    def test_grenze_des_alters_und_unbekannter_stand(self):
        for tage, erwartet_stimme in ((0, True), (5, True), (6, False)):
            q = rg.DatenStand("Quelle", self.heute - pd.Timedelta(days=tage), 5)
            z = rg.stimmen_heute([self.regel([q])], {}, heute=self.heute)[0]
            self.assertEqual(z["gewicht"] is not None, erwartet_stimme, tage)
            self.assertEqual(z["fehler"] == "", erwartet_stimme, tage)
        z = rg.stimmen_heute([self.regel([rg.DatenStand("Quelle", None, 5)])], {}, heute=self.heute)[0]
        self.assertIn("Quelle: Stand unbekannt", z["fehler"])                    # unbekannt zaehlt als zu alt
        # zwei Quellen, eine zu alt: Die Meldung nennt nur die alte
        staende = [rg.DatenStand("Frisch", self.heute, 5), rg.DatenStand("Alt", self.heute - pd.Timedelta(days=90), 70)]
        z = rg.stimmen_heute([self.regel(staende)], {}, heute=self.heute)[0]
        self.assertIn("Alt: Stand", z["fehler"])
        self.assertNotIn("Frisch", z["fehler"])
        zeilen = rg.veraltet_melden([self.regel([rg.DatenStand("Alt", self.heute - pd.Timedelta(days=9), 5,
                                                              "python makro_starten.py --neu-laden")])], self.heute)
        self.assertEqual(len(zeilen), 1)
        self.assertIn("erlaubt sind 5 Tage. Erneuern: python makro_starten.py --neu-laden", zeilen[0])

    def test_freigegebene_regel_mit_alten_zusatzdaten_heisst_unklar_nicht_verkaufen(self):
        alt = self.regel([rg.DatenStand("Makro-Zahlen von FRED", self.heute - pd.Timedelta(days=30), 5)])
        freigabe = {"regeln": {alt.name: {"freigegeben": True, "bereich": "Makro", "ziel": "GLD", "mt5": "XAUUSD",
                                          "handelbar": True, "params": {"sma": 200}}}}
        stimmen = rg.stimmen_heute([alt], freigabe, heute=self.heute)
        e = rg.entscheiden(stimmen, ["XAUUSD"], rg.erwartete_regeln(freigabe))["XAUUSD"]
        self.assertIsNone(e.investiert)                                          # halten, der Stop bleibt
        self.assertIn(rg.VERALTET, e.text)

    def test_stimme_ohne_frische_daten_steht_nicht_als_eintrag_im_schatten(self):
        import schatten_auswerten as sa
        alt = self.regel([rg.DatenStand("Makro-Zahlen von FRED", self.heute - pd.Timedelta(days=30), 5)])
        frisch = rg.Regel("SMA 200 (GLD)", "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200},
                          self.kurse)
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "regeln_stimmen.csv"
            rg.stimmen_protokollieren(rg.stimmen_heute([alt, frisch], {}, heute=self.heute), datei)
            self.assertIn(rg.VERALTET, datei.read_text(encoding="utf-8"))        # der Grund steht in der Datei
            gelesen = sa.stimmen_lesen(datei)
        self.assertEqual(sorted(gelesen["regel"]), ["SMA 200 (GLD)"])           # aber nicht als Entscheidung

    def test_makro_quelle_holt_frische_daten_und_bringt_den_stand_mit(self):
        import makro_daten as md
        import makro_demo
        import makro_starten as mst_start
        gerufen = {}

        def lade(demo, neu_laden, max_alter_stunden=None, gescheitert=None):
            gerufen.update(frist=max_alter_stunden)
            if gerufen.get("ohne_netz"):
                gescheitert["PAYEMS"] = "Keine Verbindung zu FRED: timed out"
            quellen = makro_demo.demo_makro()
            quellen["texte"] = makro_demo.demo_texte()
            return quellen, demo_daten([mst_start.TICKER], "2005-01-03", tage=1500, seed=11)
        stand = pd.Timestamp("2026-11-01 08:00")
        with mock.patch.dict("os.environ", {"FRED_API_KEY": "x"}), mock.patch.object(mst_start, "lade", lade), \
                mock.patch.object(md, "aeltester_abruf", return_value=stand):
            regeln, hinweise = rg._makro(False)
            self.assertEqual(gerufen["frist"], rg.CACHE_STUNDEN)                 # der Lauf erneuert den Cache
            namen = [q.quelle for q in regeln[0].staende]
            self.assertEqual(namen, ["Makro-Zahlen von FRED", "Fed-Texte"])
            self.assertEqual(regeln[0].staende[0].stand, stand)
            self.assertEqual(regeln[0].staende[1].stand, makro_demo.demo_texte()["datum"].max())
            self.assertEqual(hinweise, [])
            gerufen["ohne_netz"] = True
            _, hinweise = rg._makro(False)
            self.assertIn("FRED-Daten nicht erneuert (PAYEMS: Keine Verbindung", hinweise[0].grund)
            self.assertIn("Stand 01.11.2026", hinweise[0].grund)
            self.assertEqual(hinweise[0].ausfall, "")                            # kein Ausfall: Die Regel ist da
        self.assertEqual(rg._makro(True)[0][0].staende, [])                      # Demo: nichts zu erneuern

    def test_konflikt_quelle_bringt_den_letzten_tag_der_datei_mit(self):
        from geopolitik import konflikt
        tage = konflikt.demo_tageswerte(tage=900, start="2022-01-01")
        kurse = demo_daten(["GLD"], "2022-01-03", tage=760, seed=11)             # Kurse laufen weiter als die Datei
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rg, "ORDNER", Path(d)), \
                mock.patch("alternativ.basis.lade_kurse", return_value=kurse):
            (Path(d) / "geopolitik_daten").mkdir()
            tage[["meldungen", "material", "gewalt", "verbal", "goldstein", "ton"]].to_csv(
                Path(d) / "geopolitik_daten" / "gdelt_tage.csv")
            regel = rg._konflikt(False)[0][0]
        letzter_kurstag = kurse["GLD"].index[-1]
        self.assertEqual(regel.staende[0].stand, tage.index[-1])
        self.assertGreater((letzter_kurstag - tage.index[-1]).days, 100)         # die Datei ist Monate alt
        g = regel.strategie(regel.daten, regel.standard)["GLD"]
        self.assertEqual(g.index[-1], letzter_kurstag)                           # die Regel rechnet trotzdem weiter
        z = rg.stimmen_heute([regel], {}, heute=letzter_kurstag)[0]
        self.assertIsNone(z["gewicht"])
        self.assertIn("GDELT-Tageswerte (gdelt_tage.csv): Stand", z["fehler"])

    def test_alternative_daten_stand_fuer_fracht_und_suchdaten(self):
        import makro_daten as md
        from alternativ import fracht, suchinteresse
        stand = pd.Timestamp("2026-10-01 09:00")
        with mock.patch.object(md, "abruf_stand", return_value=stand) as abruf:
            q = rg._alternativ_staende(fracht.QUELLE_CASS, {})
            abruf.assert_called_once_with(fracht.CASS_SENDUNGEN)
        self.assertEqual((q[0].stand, q[0].max_alter_tage), (stand, rg.MAX_DATEN_ALTER_TAGE))
        handelstage = pd.bdate_range("2024-01-01", "2026-11-13")
        woche = pd.Series(50.0, index=pd.date_range("2024-01-07", "2026-09-06", freq="W-SUN"))
        monat = pd.Series(50.0, index=pd.date_range("2024-01-01", "2026-08-01", freq="MS"))
        for reihe, erlaubt in ((woche, 14), (monat, 40)):
            tab = suchinteresse.als_quelle(reihe, handelstage)
            q = rg._alternativ_staende("alt:trends:GLD_gold", {"alt:trends:GLD_gold": tab})[0]
            self.assertEqual((q.stand, q.max_alter_tage), (tab.index.max(), erlaubt))
            self.assertIn("GLD_gold.csv", q.quelle)
            self.assertTrue(q.veraltet(handelstage[-1]))                         # seit Wochen nichts Neues
            self.assertFalse(q.veraltet(tab.index.max() + pd.Timedelta(days=erlaubt)))
        self.assertEqual(rg._alternativ_staende("alt:eia:oel", {}), [])           # holt sich selbst frische Daten
        self.assertEqual(rg._alternativ_staende(None, {}), [])


@contextlib.contextmanager
def gesperrt(datei: Path):
    """Wie eine Datei, die gerade in Excel offen ist: Lesen geht, Schreiben gibt PermissionError."""
    echt = Path.open

    def oeffnen(pfad, mode="r", *args, **kwargs):
        if Path(pfad) == datei and any(z in mode for z in "wa+"):
            raise PermissionError(13, "Permission denied", str(pfad))
        return echt(pfad, mode, *args, **kwargs)

    with mock.patch.object(Path, "open", oeffnen):
        yield


class TestStimmenProtokoll(unittest.TestCase):
    """Funde der zweiten Gegenpruefung rund um regeln_stimmen.csv: Datei gesperrt, halbe Zeile nach einem
    Abbruch, Datei von Excel anders gespeichert. Das Mitschreiben darf daran nie scheitern oder die
    Datei unlesbar machen."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        self.datei = Path(self.ordner.name) / "regeln_stimmen.csv"
        self.nachtrag = Path(self.ordner.name) / "regeln_stimmen_nachtrag.csv"

    @staticmethod
    def stimme(regel: str, tag: str, fehler: str = "", gewicht=1.0) -> dict:
        return {"regel": regel, "bereich": "Test", "ziel": "GLD", "mt5": "XAUUSD", "freigegeben": False,
                "gewicht": gewicht, "datum": pd.Timestamp(tag), "fehler": fehler}

    def regeln_in_der_datei(self, datei=None) -> list[str]:
        kopf, zeilen, kaputt = rg.protokoll_zeilen(datei or self.datei)
        self.assertEqual((kopf, kaputt), (rg.STIMMEN_SPALTEN, []))
        return [z[1] for z in zeilen]

    def test_gesperrte_datei_die_stimmen_kommen_in_den_nachtrag_und_spaeter_an_ihren_platz(self):
        self.assertEqual(rg.stimmen_protokollieren([self.stimme("Abend 1", "2026-09-01")], self.datei), self.datei)
        with gesperrt(self.datei):
            ziel = rg.stimmen_protokollieren([self.stimme("Abend 2", "2026-09-02")], self.datei)
        self.assertEqual(ziel, self.nachtrag)                                # nichts verloren
        self.assertEqual(self.regeln_in_der_datei(), ["Abend 1"])
        self.assertEqual(self.regeln_in_der_datei(self.nachtrag), ["Abend 2"])
        self.assertEqual(rg.stimmen_protokollieren([self.stimme("Abend 3", "2026-09-03")], self.datei), self.datei)
        self.assertEqual(self.regeln_in_der_datei(), ["Abend 1", "Abend 2", "Abend 3"])   # in der Zeitfolge
        self.assertFalse(self.nachtrag.exists())

    def test_mehrere_abende_gesperrt(self):
        rg.stimmen_protokollieren([self.stimme("Abend 1", "2026-09-01")], self.datei)
        with gesperrt(self.datei):
            rg.stimmen_protokollieren([self.stimme("Abend 2", "2026-09-02")], self.datei)
            rg.stimmen_protokollieren([self.stimme("Abend 3", "2026-09-03")], self.datei)
        rg.stimmen_protokollieren([self.stimme("Abend 4", "2026-09-04")], self.datei)
        self.assertEqual(self.regeln_in_der_datei(), ["Abend 1", "Abend 2", "Abend 3", "Abend 4"])

    def test_sind_beide_dateien_gesperrt_gibt_es_einen_fehler(self):
        """Dann kann nichts geschrieben werden. Der Abendlauf faengt das ab und druckt eine Warnung."""
        (self.datei).mkdir()
        (self.nachtrag).mkdir()
        with self.assertRaises(OSError):
            rg.stimmen_protokollieren([self.stimme("A", "2026-09-01")], self.datei)

    def test_nach_einer_halben_zeile_beginnt_die_naechste_stimme_in_einer_neuen_zeile(self):
        rg.stimmen_protokollieren([self.stimme("Abend 1", "2026-09-01")], self.datei)
        with self.datei.open("ab") as f:
            f.write(b"2026-09-02 22:15:00;Halb;Test;GLD;XAUUSD")              # Abbruch mitten im Schreiben
        rg.stimmen_protokollieren([self.stimme("Abend 3", "2026-09-03")], self.datei)
        kopf, zeilen, kaputt = rg.protokoll_zeilen(self.datei)
        self.assertEqual([z[1] for z in zeilen], ["Abend 1", "Abend 3"])      # frueher klebte Abend 3 an 'Halb'
        self.assertEqual(kaputt, [3])

    def test_jede_stimme_steht_in_genau_einer_zeile(self):
        rg.stimmen_protokollieren([self.stimme("A", "2026-09-01", fehler="Zeile 1\nZeile 2; mit Semikolon\r\n"),
                                   self.stimme("B", "2026-09-01")], self.datei)
        text = self.datei.read_bytes().decode("utf-8")
        self.assertEqual(text.count("\n"), 3)                                # Kopf und zwei Stimmen
        _, zeilen, _ = rg.protokoll_zeilen(self.datei)
        self.assertEqual(zeilen[0][8], "Zeile 1 Zeile 2; mit Semikolon")

    def test_von_excel_gespeicherte_datei_wird_weitergeschrieben(self):
        """BOM oder ANSI statt UTF-8: Frueher brach das Mitschreiben mit UnicodeDecodeError ab, jeden Abend."""
        for kodierung in ("utf-8-sig", "cp1252"):
            with self.subTest(kodierung=kodierung):
                kopf = ";".join(rg.STIMMEN_SPALTEN)
                alt = "01.09.2026 22:15;Alt;Test;GLD;XAUUSD;0;1.0;01.09.2026;Fehler mit \u00fc;0"
                self.datei.write_bytes(f"{kopf}\r\n{alt}\r\n".encode(kodierung))
                rg.stimmen_protokollieren([self.stimme("Neu", "2026-09-02")], self.datei)
                self.assertEqual(self.regeln_in_der_datei(), ["Alt", "Neu"])
                self.assertEqual(rg.protokoll_text(self.datei).count("Fehler mit \u00fc"), 1)

    def test_aeltere_ansi_datei_ohne_spalte_uebung_wird_ergaenzt(self):
        kopf = ";".join(rg.STIMMEN_SPALTEN[:-1])
        self.datei.write_bytes(f"{kopf}\r\n2026-09-01 22:15;Alt;Test;GLD;XAUUSD;1;1.0;2026-09-01;\u00fc\r\n"
                               .encode("cp1252"))
        rg.stimmen_protokollieren([self.stimme("Neu", "2026-09-02")], self.datei)
        _, zeilen, _ = rg.protokoll_zeilen(self.datei)
        self.assertEqual([(z[1], z[8], z[9]) for z in zeilen], [("Alt", "\u00fc", ""), ("Neu", "", "0")])

    def test_fremde_datei_wird_nicht_umgebaut(self):
        """Steht unter dem Namen etwas ganz anderes, haengt das Programm an, baut aber nichts um. Die
        Auswertung meldet dann die fehlende Kopfzeile."""
        self.datei.write_bytes(b"Spalte1;Spalte2\r\nx;y\r\n")
        rg.stimmen_protokollieren([self.stimme("Neu", "2026-09-02")], self.datei)
        self.assertTrue(self.datei.read_bytes().startswith(b"Spalte1;Spalte2\r\nx;y\r\n"))


class TestUebungUndBestandeneRegel(unittest.TestCase):
    """Die Uebungsregel hat die Pruefung NICHT bestanden. Sobald es fuer ihr Symbol eine bestandene Regel
    gibt, darf sie deren Entscheidung nicht mehr kippen."""

    def setUp(self):
        self.alt = set(rg.UEBUNGSREGELN)
        rg.UEBUNGSREGELN.clear()
        rg.UEBUNGSREGELN.add("SMA 200 (SPY)")
        eintrag = {"freigegeben": True, "ziel": "SPY", "mt5": "US500", "handelbar": True}
        self.freigabe = {"regeln": {"gut": eintrag, "SMA 200 (SPY)": {**eintrag, "freigegeben": False}}}
        self.erwartet = rg.erwartete_regeln(self.freigabe)

    def tearDown(self):
        rg.UEBUNGSREGELN.clear()
        rg.UEBUNGSREGELN.update(self.alt)

    def urteil(self, *paare, erwartet=None):
        st = [{**stimme(name, "US500", True, g), "uebung": name == "SMA 200 (SPY)"} for name, g in paare]
        return rg.entscheiden(st, ["US500"], self.erwartet if erwartet is None else erwartet)["US500"]

    def test_uebungsregel_kann_eine_bestandene_regel_nicht_ueberstimmen(self):
        e = self.urteil(("gut", 1.0), ("SMA 200 (SPY)", 0.0))
        self.assertIs(e.investiert, True)            # frueher: Gleichstand -> raus
        self.assertEqual(e.regeln, ["gut"])
        self.assertIn("1 von 1 freigegebenen Regeln", e.text)
        self.assertIn("Uebungsregel stimmt nicht mit: SMA 200 (SPY)", e.text)
        self.assertIs(self.urteil(("gut", 0.0), ("SMA 200 (SPY)", 1.0)).investiert, False)

    def test_uebungsregel_gibt_bei_zwei_bestandenen_nicht_den_ausschlag(self):
        self.freigabe["regeln"]["zweite"] = dict(self.freigabe["regeln"]["gut"])
        erwartet = rg.erwartete_regeln(self.freigabe)
        e = self.urteil(("gut", 1.0), ("zweite", 0.0), ("SMA 200 (SPY)", 1.0), erwartet=erwartet)
        self.assertIs(e.investiert, False)           # 1 von 2 bestandenen: Gleichstand heisst nicht investiert
        self.assertIn("1 von 2", e.text)

    def test_fehlt_die_bestandene_regel_entscheidet_nicht_die_uebungsregel(self):
        e = self.urteil(("SMA 200 (SPY)", 1.0))      # "gut" konnte nicht geladen werden
        self.assertIsNone(e.investiert)
        self.assertIn("gut", e.text)

    def test_allein_entscheidet_die_uebungsregel_weiter_und_ist_markiert(self):
        del self.freigabe["regeln"]["gut"]
        e = self.urteil(("SMA 200 (SPY)", 1.0), erwartet=rg.erwartete_regeln(self.freigabe))
        self.assertIs(e.investiert, True)
        self.assertIn("1 von 1 Uebungsregeln", e.text)
        self.assertIn("[UEBUNG: SMA 200 (SPY)]", e.text)
        self.assertNotIn("freigegebenen", e.text)

    def test_bestandene_uebungsregel_zaehlt_als_normale_regel(self):
        self.freigabe["regeln"]["SMA 200 (SPY)"]["freigegeben"] = True
        erwartet = rg.erwartete_regeln(self.freigabe)
        self.assertEqual(erwartet.nur_uebung, frozenset())
        e = rg.entscheiden([stimme("gut", "US500", True, 1.0)], ["US500"], erwartet)["US500"]
        self.assertIsNone(e.investiert)              # dann MUSS sie abstimmen; fehlt sie, ist es unklar


class TestUebung(unittest.TestCase):
    def test_uebungsregel_handelt_und_ist_markiert(self):
        kurse = demo_daten(["SPY"], "2015-01-01", tage=800, seed=2)
        r = rg.Regel("SMA 200 (SPY)", "Grundregel", "SPY", v.sma_strategie, [{"sma": 200}], {"sma": 200}, kurse)
        alt = set(rg.UEBUNGSREGELN)
        try:
            rg.UEBUNGSREGELN.clear()
            rg.UEBUNGSREGELN.add("SMA 200 (SPY)")
            st = rg.stimmen_heute([r], {}, heute=kurse["SPY"].index[-1])
            self.assertTrue(st[0]["freigegeben"] and st[0]["uebung"])
            e = rg.entscheiden(st, ["US500"])["US500"]
            self.assertIn("UEBUNG", e.text)
            self.assertEqual(e.regeln, ["SMA 200 (SPY)"])
            rg.UEBUNGSREGELN.clear()
            st = rg.stimmen_heute([r], {}, heute=kurse["SPY"].index[-1])
            self.assertFalse(st[0]["freigegeben"])
        finally:
            rg.UEBUNGSREGELN.clear()
            rg.UEBUNGSREGELN.update(alt)

    def test_uebungsregel_steht_im_protokoll_nicht_als_freigegeben(self):
        import csv
        kurse = demo_daten(["SPY", "GLD"], "2015-01-01", tage=800, seed=2)
        regeln = [rg.Regel(f"SMA 200 ({t})", "Grundregel", t, v.sma_strategie, [{"sma": 200}], {"sma": 200},
                           {t: kurse[t]}) for t in ("SPY", "GLD")]
        freigabe = {"regeln": {"SMA 200 (GLD)": {"freigegeben": True, "params": {"sma": 200}}}}
        alt = set(rg.UEBUNGSREGELN)
        rg.UEBUNGSREGELN.clear()
        rg.UEBUNGSREGELN.add("SMA 200 (SPY)")
        try:
            st = rg.stimmen_heute(regeln, freigabe, heute=kurse["SPY"].index[-1])
        finally:
            rg.UEBUNGSREGELN.clear()
            rg.UEBUNGSREGELN.update(alt)
        self.assertEqual([(z["freigegeben"], z["geprueft"], z["uebung"]) for z in st],
                         [(True, False, True), (True, True, False)])       # beide stimmen mit, nur eine ist geprueft
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "stimmen.csv"
            # Eine aeltere Datei: noch ohne die Spalte 'uebung', mit einem Semikolon im Fehlertext
            with datei.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f, delimiter=";").writerows([rg.STIMMEN_SPALTEN[:-1], [
                    "2026-11-19 22:00", "SMA 200 (SPY)", "Grundregel", "SPY", "US500", 1, 1.0, "2026-11-19", "a; b"]])
            rg.stimmen_protokollieren(st, datei)
            with datei.open(newline="", encoding="utf-8") as f:
                zeilen = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual(list(zeilen[0]), rg.STIMMEN_SPALTEN)
        self.assertEqual((zeilen[0]["fehler"], zeilen[0]["uebung"]), ("a; b", ""))   # alte Zeile bleibt heil
        je_regel = {z["regel"]: (z["freigegeben"], z["uebung"]) for z in zeilen[1:]}
        self.assertEqual(je_regel, {"SMA 200 (SPY)": ("0", "1"), "SMA 200 (GLD)": ("1", "0")})


class TestSammeln(unittest.TestCase):
    def test_fehlender_fred_schluessel_wird_gemeldet(self):
        import os
        alt = os.environ.pop("FRED_API_KEY", None)
        try:
            regeln, hinweise = rg.sammeln(demo=False, nur=["Makro"])
        finally:
            if alt is not None:
                os.environ["FRED_API_KEY"] = alt
        self.assertEqual(regeln, [])
        self.assertTrue(any("FRED_API_KEY" in h.grund for h in hinweise))

    def test_kaputte_quelle_stoppt_die_anderen_nicht(self):
        def kaputt(demo):
            raise RuntimeError("Absicht")
        alt = dict(rg.QUELLEN)
        rg.QUELLEN.clear()
        rg.QUELLEN.update({"Kaputt": kaputt, "Grundregel": alt["Grundregel"]})
        try:
            regeln, hinweise = rg.sammeln(demo=True)
        finally:
            rg.QUELLEN.clear()
            rg.QUELLEN.update(alt)
        self.assertEqual({r.ziel for r in regeln}, {"GLD", "SPY"})
        self.assertTrue(any(h.bereich == "Kaputt" for h in hinweise))


    def test_zwei_regeln_mit_gleichem_namen_brechen_ab(self):
        def doppelt(demo):                           # dieselben Namen wie die Grundregel, aber andere Regeln
            return rg._grundregel(demo)
        alt = dict(rg.QUELLEN)
        rg.QUELLEN.clear()
        rg.QUELLEN.update({"Grundregel": alt["Grundregel"], "Kopie": doppelt})
        try:
            with self.assertRaises(ValueError) as e:
                rg.sammeln(demo=True)
            self.assertIn("SMA 200 (GLD)", str(e.exception))
            # Die Pruefung bricht sauber ab, bevor sie etwas rechnet oder speichert
            with tempfile.TemporaryDirectory() as d:
                ordner = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO
                rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = Path(d), Path(d) / "f.json", Path(d) / "f_demo.json"
                try:
                    with self.assertRaises(SystemExit) as ende:
                        rp.main(["--demo"])
                finally:
                    rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = ordner
                self.assertIn("denselben Namen", str(ende.exception))
                self.assertEqual(list(Path(d).iterdir()), [])
        finally:
            rg.QUELLEN.clear()
            rg.QUELLEN.update(alt)


class TestHypothesen(unittest.TestCase):
    def test_jede_regel_hat_einen_vollstaendigen_eintrag(self):
        hyp = rg.hypothesen_laden()
        regeln, _ = rg.sammeln(demo=True)
        self.assertGreater(len(regeln), 10)
        for r in regeln:
            eintrag = rg.hypothese_fuer(r.name, hyp)
            self.assertIsNotNone(eintrag, f"{r.name} fehlt in HYPOTHESEN.md")
            self.assertTrue(hyp[eintrag]["vollstaendig"], f"Eintrag {eintrag} ist unvollstaendig")
            # Wer ein fertig gebautes Merkmal mitbringt, braucht einen Bau-Check (sonst wird er nicht geprueft)
            if v.traegt_fertige_daten(r.strategie):
                self.assertIsNotNone(r.bau_check, f"{r.name} bringt fertige Daten mit, aber keinen Bau-Check")
        self.assertEqual({r.name for r in regeln if r.bau_check}, {"31-35 Makro-Score", "56 Konflikt-Index"})

    def test_lesen_und_zuordnen(self):
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "HYPOTHESEN.md"
            datei.write_text(
                "# Buch\n```\n## Muster im Code-Block\n- **Idee:** x\n```\n"
                "## SMA 200\n- **Idee:** Dem Trend folgen, solange er haelt\n"
                "- **Was die Idee widerlegt:** nicht besser als Halten\n"
                "- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachtraeglich)\n"
                "## SMA 200 Spezial\n- **Idee:** Dem Trend folgen, aber anders\n"
                "- **Was die Idee widerlegt:** nicht besser als die einfache Regel\n"
                "- **Vor dem ersten Test mit echten Kursen festgelegt:** ja\n"
                "## Halb\n- **Idee:** hier steht nur die Idee\n", encoding="utf-8")
            hyp = rg.hypothesen_laden(datei)
        self.assertEqual(set(hyp), {"SMA 200", "SMA 200 Spezial", "Halb"})
        self.assertEqual((hyp["SMA 200"]["vorab"], hyp["SMA 200"]["vollstaendig"]), (False, True))
        self.assertEqual((hyp["SMA 200 Spezial"]["vorab"], hyp["SMA 200 Spezial"]["vollstaendig"]), (True, True))
        self.assertFalse(hyp["Halb"]["vollstaendig"])
        self.assertEqual(rg.hypothese_fuer("SMA 200 (GLD)", hyp), "SMA 200")
        self.assertEqual(rg.hypothese_fuer("SMA 200 Spezial (SPY)", hyp), "SMA 200 Spezial")   # laengster Treffer
        self.assertIsNone(rg.hypothese_fuer("Ganz neue Regel", hyp))

    def _buch(self, text: str) -> dict:
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "HYPOTHESEN.md"
            datei.write_text(text, encoding="utf-8")
            return rg.hypothesen_laden(datei)

    MUSTER = ("```\n## Name der Regel\n- **Idee:** was die Regel tut und warum das Geld bringen soll\n"
              "- **Was die Idee widerlegt:** ein Ergebnis, bei dem wir die Idee aufgeben\n"
              "- **Vor dem ersten Test mit echten Kursen festgelegt:** ja oder nein\n```\n")
    VORAB = "- **Vor dem ersten Test mit echten Kursen festgelegt:** "

    def test_pflichtfelder_muessen_wirklich_ausgefuellt_sein(self):
        widerlegt = "- **Was die Idee widerlegt:** nichts besser als Halten\n"
        idee = "- **Idee:** Dem Trend folgen, solange er haelt\n"
        hyp = self._buch(
            self.MUSTER
            + "## Gut\n" + idee + widerlegt + self.VORAB + "ja (noch nie getestet)\n"
            + "## Idee leer\n- **Idee:**\n" + widerlegt + self.VORAB + "nein\n"
            + "## Idee fehlt\n" + widerlegt + self.VORAB + "nein\n"          # 'Idee' steckt nur in 'Was die Idee ...'
            + "## Muster kopiert\n- **Idee:** was die Regel tut und warum das Geld bringen soll\n"
            "- **Was die Idee widerlegt:** ein Ergebnis, bei dem wir die Idee aufgeben\n"
            + self.VORAB + "ja oder nein\n"
            + "## Unklar\n" + idee + widerlegt + self.VORAB + "ja oder nein, mal sehen\n"
            + "## Nachtraeglich\n" + idee + widerlegt + self.VORAB + "nein (nachtraeglich)\n")
        self.assertEqual({n: (e["vollstaendig"], e["vorab"]) for n, e in hyp.items()},
                         {"Gut": (True, True), "Idee leer": (False, False), "Idee fehlt": (False, False),
                          "Muster kopiert": (False, False), "Unklar": (False, False),
                          "Nachtraeglich": (True, False)})

    def test_eintrag_endet_an_jeder_ueberschrift(self):
        """Fund der zweiten Gegenpruefung: Ein Eintrag endete nur an '## '. Hinter '##B' (Leerzeichen
        vergessen), '### B' oder '# Kapitel' liefen die Zeilen des fremden Abschnitts in den Eintrag davor.
        Aus 'nein (nachtraeglich)' wurde so ein 'ja', und ein halber Eintrag wurde 'vollstaendig'."""
        idee = "- **Idee:** Dem Trend folgen, solange er haelt\n"
        widerlegt = "- **Was die Idee widerlegt:** nichts besser als Halten\n"
        fremd = idee + widerlegt + self.VORAB + "ja\n"
        for ueberschrift in ("##B", "### B", "# Kapitel", "  ## Eingerueckt"):
            with self.subTest(ueberschrift=ueberschrift):
                hyp = self._buch("## A\n" + idee + ueberschrift + "\n" + fremd)
                self.assertEqual(hyp, {"A": {"vorab": False, "vollstaendig": False, "familie": False}})
                hyp = self._buch("## A\n" + idee + widerlegt + self.VORAB + "nein (nachtraeglich)\n"
                                 + ueberschrift + "\n" + fremd)
                self.assertEqual(hyp, {"A": {"vorab": False, "vollstaendig": True, "familie": False}})

    def test_platzhalter_fliesstext_und_doppelte_felder_zaehlen_nicht(self):
        """Fund der zweiten Gegenpruefung: '-' oder '?' galt als ausgefuellt, ebenso jeder Satz im
        Fliesstext, der mit 'Idee ...:' beginnt. 'ja - eigentlich nein' galt als klares Ja."""
        idee = "- **Idee:** Dem Trend folgen, solange er haelt\n"
        widerlegt = "- **Was die Idee widerlegt:** nichts besser als Halten\n"
        hyp = self._buch(
            "## Platzhalter\n- **Idee:** -\n- **Was die Idee widerlegt:** ?\n" + self.VORAB + "ja\n"
            + "## Zu kurz\n- **Idee:** Trend\n" + widerlegt + self.VORAB + "ja\n"
            + "## Fliesstext\nIdee: Dem Trend folgen, solange er haelt\nWas die Idee widerlegt: nichts besser als "
            "Halten\nVor dem ersten Test mit echten Kursen festgelegt: ja\n"
            + "## Ja aber\n" + idee + widerlegt + self.VORAB + "ja - eigentlich nein\n"
            + "## Ja Komma\n" + idee + widerlegt + self.VORAB + "ja, fast\n"
            + "## Zweimal anders\n" + idee + widerlegt + self.VORAB + "nein (nachtraeglich)\n" + self.VORAB + "ja\n"
            + "## Zweimal gleich\n" + idee + idee + widerlegt + self.VORAB + "ja\n"
            + "## Mit Punkt\n" + idee + widerlegt + self.VORAB + "Ja (noch nie getestet).\n"
            + "## Stern als Aufzaehlung\n" + (idee + widerlegt + self.VORAB + "nein\n").replace("- **", "* **"))
        self.assertEqual({n: (e["vollstaendig"], e["vorab"]) for n, e in hyp.items()},
                         {"Platzhalter": (False, True), "Zu kurz": (False, True), "Fliesstext": (False, False),
                          "Ja aber": (False, False), "Ja Komma": (False, False),
                          "Zweimal anders": (False, False), "Zweimal gleich": (True, True),
                          "Mit Punkt": (True, True), "Stern als Aufzaehlung": (True, False)})

    def test_neue_regel_erbt_keinen_fremden_eintrag(self):
        eintrag = "- **Idee:** x\n- **Was die Idee widerlegt:** y\n" + self.VORAB + "nein\n"
        hyp = self._buch("## SMA 200\n" + eintrag + "## Trend-Korb\n" + eintrag + "## 79 Suchinteresse *\n" + eintrag)
        self.assertEqual(set(hyp), {"SMA 200", "Trend-Korb", "79 Suchinteresse"})    # der Stern gehoert nicht zum Namen
        for name in ("SMA 200", "SMA 200 (GLD)", "SMA 200 (SPY)"):
            self.assertEqual(rg.hypothese_fuer(name, hyp), "SMA 200", name)
        for name in ("SMA 2000 (GLD)", "SMA 200 mit Hebel 3 (SPY)", "SMA 200(GLD)", "Trend-Korb v2 mit Optimierung",
                     # Fund der zweiten Gegenpruefung: Es reichte, dass nach dem Namen ' (' kam
                     "SMA 200 (SPY) mit Hebel 3", "SMA 200 (SPY) (neu)", "SMA 200 ((SPY))", "SMA 200 (SPY",
                     "SMA 200 (SPY) "):
            self.assertIsNone(rg.hypothese_fuer(name, hyp), name)
        # Familien-Eintrag (Stern): eine Regel je Suchbegriff, alle unter derselben Idee
        self.assertEqual(rg.hypothese_fuer("79 Suchinteresse gold kaufen (GLD)", hyp), "79 Suchinteresse")
        self.assertIsNone(rg.hypothese_fuer("79 Suchinteressen (GLD)", hyp))

    def test_regel_ohne_hypothese_wird_nicht_geprueft(self):
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)
        ohne = rg.Regel("Namenlose Idee", "Test", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200}, kurse)
        with tempfile.TemporaryDirectory() as d:
            alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln
            rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = Path(d), Path(d) / "f.json", Path(d) / "f_demo.json"
            rg.sammeln = lambda demo=False, nur=None: ([ohne], [])
            try:
                inhalt = rp.main(["--demo", "--zufall", "10"])
            finally:
                rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln = alt
        e = inhalt["regeln"]["Namenlose Idee"]
        self.assertIn("keine Hypothese", e["urteil"])
        self.assertFalse(e["freigegeben"])
        self.assertNotIn("werte", e)                        # gar nicht erst gerechnet
        self.assertEqual(inhalt["versuche_gezaehlt"], 0)    # also auch kein Versuch im Buch


class TestStandardPfade(unittest.TestCase):
    """Kleiner Fund der zweiten Gegenpruefung: Der Standard-Pfad stand als Vorgabewert in der Funktion und war
    damit beim Import festgelegt. Wer den Ordner danach umstellte, las weiter die alte Datei."""

    def test_freigabe_laden_sieht_erst_beim_aufruf_nach(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "regeln_freigabe.json"
            datei.write_text(json.dumps({"regeln": {"Nur hier": {"freigegeben": True}}}), encoding="utf-8")
            with mock.patch.object(rg, "FREIGABE_DATEI", datei):
                self.assertEqual(list(rg.freigabe_laden()["regeln"]), ["Nur hier"])
                self.assertEqual(rg.freigabe_laden(Path(d) / "gibt_es_nicht.json"), {})

    def test_schluessel_und_suchdaten_sehen_erst_beim_aufruf_nach(self):
        import os
        from unittest import mock
        import schluessel
        from alternativ import suchinteresse
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "schluessel.env"
            datei.write_text("ARGOS_TEST_NUR_HIER=1\n", encoding="utf-8")
            with mock.patch.object(schluessel, "DATEI", datei), mock.patch.dict(os.environ):
                self.assertEqual(schluessel.laden(), ["ARGOS_TEST_NUR_HIER"])
            (Path(d) / "DEMO_test.csv").write_text("datum,wert\n2020-01-01,1\n", encoding="utf-8")
            with mock.patch.object(suchinteresse, "TRENDS_ORDNER", Path(d)):
                self.assertEqual([p.name for _, p in suchinteresse.dateien().values()], ["DEMO_test.csv"])


class TestSchluessel(unittest.TestCase):
    def test_datei_setzt_nur_fehlende_variablen(self):
        import os
        import schluessel
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "schluessel.env"
            datei.write_text("# Kommentar\nTEST_ARGOS_A=eins\nTEST_ARGOS_B=\"zwei\"\n", encoding="utf-8")
            os.environ["TEST_ARGOS_B"] = "schon da"
            try:
                namen = schluessel.laden(datei)
                self.assertEqual(namen, ["TEST_ARGOS_A"])
                self.assertEqual(os.environ["TEST_ARGOS_A"], "eins")
                self.assertEqual(os.environ["TEST_ARGOS_B"], "schon da")
            finally:
                os.environ.pop("TEST_ARGOS_A", None)
                os.environ.pop("TEST_ARGOS_B", None)

    def test_gitignore_schuetzt_die_datei(self):
        self.assertIn("*.env", (Path(__file__).parent / ".gitignore").read_text(encoding="utf-8"))


class TestPruefen(unittest.TestCase):
    def test_demo_lauf_schreibt_nur_demo_freigabe(self):
        with tempfile.TemporaryDirectory() as d:
            alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO
            rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = Path(d), Path(d) / "f.json", Path(d) / "f_demo.json"
            try:
                inhalt = rp.main(["--demo", "--nur", "Grundregel", "--zufall", "20"])
            finally:
                rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = alt
            self.assertFalse((Path(d) / "f.json").exists())
            gespeichert = json.loads((Path(d) / "f_demo.json").read_text(encoding="utf-8"))
        self.assertTrue(gespeichert["kuenstlich"])
        self.assertEqual(set(inhalt["regeln"]), {"SMA 200 (GLD)", "SMA 200 (SPY)"})
        for e in inhalt["regeln"].values():
            self.assertEqual(set(e["pruefungen"]), {"walk_forward", "doppelte_kosten", "besser_als_halten",
                                                   "timing_kein_zufall", "deflated_sharpe"})
            self.assertEqual(e["freigegeben"], e["punkte"] >= rp.MIN_PUNKTE)
            # Pruefung 1 richtet sich nach der robusten Walk-Forward-Kennzahl (uebertragung)
            self.assertEqual(e["pruefungen"]["walk_forward"], e["werte"]["wf_bestanden"])
            self.assertIn("wf_training", e["werte"])
            self.assertIn("wf_test", e["werte"])

    def _echter_lauf(self, ordner, argv, regeln, hinweise=()):
        """regeln_pruefen wie mit echten Daten laufen lassen, aber mit Regeln aus kuenstlichen Kursen."""
        alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln
        rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = ordner, ordner / "f.json", ordner / "f_demo.json"
        rg.sammeln = lambda demo=False, nur=None: (regeln, list(hinweise))
        try:
            return rp.main(argv + ["--zufall", "10"])
        finally:
            rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln = alt

    def test_versuchsbuch_zaehlt_ueber_laeufe_hinweg(self):
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            erster = self._echter_lauf(d, [], regeln)
            self.assertEqual(erster["versuche_gezaehlt"], 6)              # 2 Regeln x 3 Varianten
            self.assertTrue((d / rp.VERSUCHSBUCH).exists())
            self.assertTrue((d / "f.json").exists())
            # Zweiter Gesamt-Lauf nur mit EINER Regel: Die drei Varianten der anderen zaehlen weiter mit
            zweiter = self._echter_lauf(d, [], regeln[:1])
            self.assertEqual(zweiter["versuche_gezaehlt"], 6)
            self.assertEqual(zweiter["deflated_huerde"], erster["deflated_huerde"])

    def test_ausfall_einer_quelle_entzieht_keine_freigabe(self):
        frei = {"bereich": "Makro", "ziel": "GLD", "mt5": "XAUUSD", "handelbar": True, "freigegeben": True,
                "punkte": 5, "urteil": "5/5 -> FREIGEGEBEN fuer Paper Trading", "params": {"schwelle": 0.0},
                "pruefungen": {k: True for k in rp.KURZ}, "werte": {"sharpe_oos": 1.1}}
        alte_liste = {"geprueft_am": "2026-11-01T10:00", "kuenstlich": False, "versuche_gezaehlt": 0,
                      "regeln": {"31-35 Makro-Score": frei, "Gibt es nicht mehr": {**frei, "bereich": "Grundregel"},
                                 "Nie frei": {**frei, "freigegeben": False}}}
        kein_netz = [rg.Hinweis("Makro", "alle", "Fehler: ConnectionError: kein Netz", "", ausfall="bereich")]
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "f.json").write_text(json.dumps(alte_liste), encoding="utf-8")
            inhalt = self._echter_lauf(d, [], rg._grundregel(True)[0], kein_netz)
            e = inhalt["regeln"]["31-35 Makro-Score"]
            self.assertTrue(e["freigegeben"])                    # der Ausfall hat die Freigabe nicht entzogen
            heute = str(pd.Timestamp.today().date())
            self.assertEqual(e["nicht_neu_geprueft_seit"], heute)
            self.assertIn("nicht neu geprueft", e["urteil"])
            self.assertIn("NICHT neu geprueft", (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
            # Sicherheitsnetz: Die Regel fehlt, OHNE dass eine Quelle einen Ausfall gemeldet hat. Das kann
            # ein stiller Teil-Ausfall sein, also bleibt auch ihre Freigabe vorerst stehen - und es steht laut da
            weg = inhalt["regeln"]["Gibt es nicht mehr"]
            self.assertTrue(weg["freigegeben"])
            self.assertIn(rp.OHNE_MELDUNG, weg["urteil"])
            bericht = (d / "regeln_bericht.txt").read_text(encoding="utf-8")
            self.assertIn("Gibt es nicht mehr: seit", bericht)
            self.assertIn("--vergessen", bericht)
            self.assertNotIn("Nie frei", inhalt["regeln"])       # war nie freigegeben: nichts zu behalten
            self.assertIn("SMA 200 (GLD)", inhalt["regeln"])     # die anderen Regeln wurden normal geprueft
            # Der Holdout bleibt fuer so eine Regel zu, bis sie wieder geprueft werden konnte
            alt = rg.ORDNER, rg.FREIGABE_DATEI
            rg.ORDNER, rg.FREIGABE_DATEI = d, d / "f.json"
            try:
                self.assertIsNone(rp.holdout_oeffnen("31-35 Makro-Score", eingabe=lambda frage: rp.HOLDOUT_WORT))
            finally:
                rg.ORDNER, rg.FREIGABE_DATEI = alt
            # Noch ein Lauf mit Ausfall: Das Datum des ersten Ausfalls bleibt stehen
            wieder = self._echter_lauf(d, [], [], kein_netz)
            self.assertEqual(wieder["regeln"]["31-35 Makro-Score"]["nicht_neu_geprueft_seit"], heute)
            self.assertEqual(wieder["regeln"]["31-35 Makro-Score"]["urteil"].count("nicht neu geprueft"), 1)
            # Steht im Tresor ein verlorener Holdout, sperrt er die Regel auch waehrend eines Ausfalls
            v.HoldoutTresor(d / rp.TRESOR).oeffnen("31-35 Makro-Score", {}, pd.Timestamp("2024-01-02"), {
                "tuer": rp.TUER, "am": "2026-11-20 12:00", "sharpe": -0.2, "bestanden": False})
            gesperrt = self._echter_lauf(d, [], [], kein_netz)["regeln"]["31-35 Makro-Score"]
            self.assertFalse(gesperrt["freigegeben"])
            self.assertIn("Holdout NICHT bestanden: gesperrt | nicht neu geprueft seit", gesperrt["urteil"])

    def test_freigabe_ohne_neue_pruefung_verfaellt_nach_45_tagen(self):
        import datetime as dt
        alt = {"regeln": {
            "Lange weg": {"bereich": "Makro", "freigegeben": True, "urteil": "5/5 | nicht neu geprueft seit "
                          "2026-09-01 (kein Netz)", "nicht_neu_geprueft_seit": "2026-09-01"},
            "Kurz weg": {"bereich": "Makro", "freigegeben": True, "urteil": "5/5",
                         "nicht_neu_geprueft_seit": "2026-11-01"},
            "Im Holdout gescheitert": {"bereich": "Makro", "freigegeben": False, "urteil": "5/5 | Holdout NICHT "
                                       "bestanden: gesperrt", "holdout": {"bestanden": False}},
            "Nur eine Regel": {"bereich": "Alternative Daten", "freigegeben": True, "urteil": "5/5"},
            "Andere Regel": {"bereich": "Alternative Daten", "freigegeben": True, "urteil": "5/5"}}}
        hinweise = [rg.Hinweis("Makro", "31-35", "FRED_API_KEY fehlt", "", ausfall="bereich"),
                    rg.Hinweis("Alternative Daten", "Nur eine Regel", "Daten fehlen", "", ausfall="regel"),
                    rg.Hinweis("Alternative Daten", "-", "nur eine Meldung", "")]
        ergebnisse = {}
        behalten, verfallen = rp.ausgefallene_uebernehmen(ergebnisse, alt, hinweise, dt.date(2026, 11, 20))
        self.assertEqual((behalten, verfallen), (["Kurz weg", "Nur eine Regel", "Andere Regel"], ["Lange weg"]))
        self.assertFalse(ergebnisse["Lange weg"]["freigegeben"])
        self.assertIn("Freigabe verfallen", ergebnisse["Lange weg"]["urteil"])
        self.assertEqual(ergebnisse["Lange weg"]["urteil"].count("nicht neu geprueft"), 1)
        self.assertTrue(ergebnisse["Kurz weg"]["freigegeben"])
        self.assertEqual(ergebnisse["Nur eine Regel"]["nicht_neu_geprueft_seit"], "2026-11-20")
        # Die Sperre nach einem verlorenen Holdout ueberlebt den Ausfall, auch ohne Freigabe
        self.assertEqual(ergebnisse["Im Holdout gescheitert"]["holdout"], {"bestanden": False})
        self.assertFalse(ergebnisse["Im Holdout gescheitert"]["freigegeben"])
        # Der Hinweis galt nur fuer EINE Regel des Bereichs. Die andere fehlt ohne Meldung: Auch sie bleibt
        # vorerst stehen (Sicherheitsnetz), aber mit einem eigenen Grund
        self.assertTrue(ergebnisse["Andere Regel"]["freigegeben"])
        self.assertIn(rp.OHNE_MELDUNG, ergebnisse["Andere Regel"]["urteil"])
        self.assertIn("(Daten fehlen)", ergebnisse["Nur eine Regel"]["urteil"])

    FREI = {"bereich": "Grundregel", "ziel": "GLD", "mt5": "XAUUSD", "handelbar": True, "freigegeben": True,
            "punkte": 5, "urteil": "5/5 -> FREIGEGEBEN fuer Paper Trading", "params": {"sma": 200},
            "pruefungen": {k: True for k in rp.KURZ}, "werte": {"sharpe_oos": 1.1}}

    def _liste(self, ordner, **regeln):
        (ordner / "f.json").write_text(json.dumps({"geprueft_am": "2026-11-01T10:00", "kuenstlich": False,
                                                   "versuche_gezaehlt": 0, "regeln": regeln}), encoding="utf-8")

    def test_fehlt_nur_ein_kurs_meldet_die_grundregel_genau_diese_regel(self):
        from unittest import mock
        from backtest_mit_risiko import demo_daten
        nur_spy = demo_daten(["SPY"], "2005-01-03", tage=3000, seed=7)
        with mock.patch("alternativ.basis.lade_kurse", return_value=nur_spy):
            regeln, hinweise = rg._grundregel(False)
        self.assertEqual([r.name for r in regeln], ["SMA 200 (SPY)"])
        self.assertEqual([(h.regeln, h.ausfall) for h in hinweise], [("SMA 200 (GLD)", "regel")])
        self.assertIn("GLD", hinweise[0].grund)

    def test_fehlender_kurs_entzieht_die_freigabe_nicht_und_steht_im_bericht(self):
        """Fund der zweiten Gegenpruefung: Yahoo liefert nur EINEN Kurs nicht, und die Freigabe war still weg."""
        regeln, _ = rg._grundregel(True)
        spy = [r for r in regeln if r.ziel == "SPY"]
        fehlt = [rg.Hinweis("Grundregel", "SMA 200 (GLD)", "keine Kurse fuer GLD erhalten", "", ausfall="regel")]
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._liste(d, **{"SMA 200 (GLD)": self.FREI})
            inhalt = self._echter_lauf(d, [], spy, fehlt)
            e = inhalt["regeln"]["SMA 200 (GLD)"]
            self.assertTrue(e["freigegeben"])
            self.assertIn("keine Kurse fuer GLD erhalten", e["urteil"])
            bericht = (d / "regeln_bericht.txt").read_text(encoding="utf-8")
            self.assertIn("NICHT neu geprueft: SMA 200 (GLD)", bericht)
            # Abends ist der Markt damit weiter 'investiert', nicht 'keine freigegebene Regel'
            self.assertEqual(rg.erwartete_regeln(inhalt)["XAUUSD"], ["SMA 200 (GLD)"])

    def test_fehler_beim_pruefen_einer_freigegebenen_regel_ist_kein_durchfallen(self):
        regeln, _ = rg._grundregel(True)
        gld = next(r for r in regeln if r.ziel == "GLD")

        def kaputt(daten, params):
            raise RuntimeError("halbe Daten")
        gld.strategie = kaputt
        kurz = next(r for r in regeln if r.ziel == "SPY")
        kurz.daten = {"SPY": kurz.daten["SPY"].iloc[:300]}       # diesmal kam nur ein Rest der Kurse an
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._liste(d, **{"SMA 200 (GLD)": self.FREI,
                              "SMA 200 (SPY)": {**self.FREI, "ziel": "SPY", "mt5": "US500"}})
            inhalt = self._echter_lauf(d, [], regeln)
            for name, grund in (("SMA 200 (GLD)", "Fehler bei der Pruefung: RuntimeError"),
                                ("SMA 200 (SPY)", "diesmal zu wenig Daten erhalten")):
                e = inhalt["regeln"][name]
                self.assertTrue(e["freigegeben"], name)
                self.assertIn(grund, e["urteil"])
                self.assertEqual(e["punkte"], 5)                 # der alte Eintrag steht noch ganz da
            # Eine Regel, die NIE freigegeben war, bekommt bei einem Fehler keinen alten Eintrag zurueck
            self._liste(d, **{"SMA 200 (GLD)": {**self.FREI, "freigegeben": False, "urteil": "3/5"}})
            ohne = self._echter_lauf(d, [], regeln)["regeln"]["SMA 200 (GLD)"]
            self.assertFalse(ohne["freigegeben"])
            self.assertIn("Fehler: halbe Daten", ohne["urteil"])

    def test_echtes_durchfallen_entzieht_die_freigabe_und_steht_laut_im_bericht(self):
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._liste(d, **{"SMA 200 (GLD)": self.FREI})
            inhalt = self._echter_lauf(d, [], regeln)            # auf Zufallskursen besteht die Regel nicht
            self.assertFalse(inhalt["regeln"]["SMA 200 (GLD)"]["freigegeben"])
            bericht = (d / "regeln_bericht.txt").read_text(encoding="utf-8")
            self.assertIn("Freigabe verloren seit dem letzten Gesamt-Lauf", bericht)
            self.assertIn("SMA 200 (GLD): " + inhalt["regeln"]["SMA 200 (GLD)"]["urteil"], bericht)

    def test_vergessen_nimmt_eine_entfernte_regel_bewusst_aus_der_liste(self):
        alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = d, d / "f.json", d / "f_demo.json"
            try:
                self._liste(d, **{"Alte Regel": {**self.FREI, "nicht_neu_geprueft_seit": "2026-11-10",
                                                 "urteil": "5/5 | nicht neu geprueft seit 2026-11-10 (weg)"},
                                  "Gesperrt": {**self.FREI, "freigegeben": False, "holdout": {"bestanden": False}}})
                self.assertIsNone(rp.main(["--vergessen", "Gibt es nicht"]))
                e = rp.main(["--vergessen", "Alte Regel"])
                self.assertFalse(e["freigegeben"])
                self.assertNotIn("nicht_neu_geprueft_seit", e)
                self.assertIn("auf Wunsch entfernt am", e["urteil"])
                liste = rg.freigabe_laden(d / "f.json")
                self.assertNotIn("XAUUSD", rg.erwartete_regeln(liste))   # abends wartet niemand mehr auf sie
                self.assertIsNone(rp.main(["--vergessen", "Alte Regel"]))    # zweimal geht nicht
                self.assertTrue(rp.main(["--vergessen", "Gesperrt"])["holdout"] == {"bestanden": False})
            finally:
                rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = alt
            # Der naechste Gesamt-Lauf laesst die entfernte Regel weg. Nur die Holdout-Sperre bleibt stehen.
            inhalt = self._echter_lauf(d, [], [])
            self.assertNotIn("Alte Regel", inhalt["regeln"])
            self.assertEqual(inhalt["regeln"]["Gesperrt"]["holdout"], {"bestanden": False})
            self.assertFalse(inhalt["regeln"]["Gesperrt"]["freigegeben"])
            with self.assertRaises(SystemExit):
                rp.main(["--vergessen", "x", "--holdout", "y"])

    def test_freigabe_verfaellt_auch_ohne_gesamt_lauf(self):
        """Der Abendlauf liest die Liste mit freigabe_heute: Ein alter Vermerk zaehlt dann nicht mehr."""
        import datetime as dt
        liste = {"geprueft_am": "2026-09-01T10:00", "regeln": {
            "Lange weg": {**self.FREI, "nicht_neu_geprueft_seit": "2026-09-01"},
            "Kurz weg": {**self.FREI, "nicht_neu_geprueft_seit": "2026-11-01"},
            "Kaputtes Datum": {**self.FREI, "nicht_neu_geprueft_seit": "irgendwann"},
            "Normal": dict(self.FREI)}}
        heute = dt.date(2026, 11, 20)
        self.assertEqual(rg.verfallene_freigaben(liste, heute), ["Lange weg", "Kaputtes Datum", "Normal"])
        gilt, verfallen = rg.freigabe_heute(liste, heute)
        self.assertEqual(verfallen, ["Lange weg", "Kaputtes Datum", "Normal"])
        self.assertEqual({n: e["freigegeben"] for n, e in gilt["regeln"].items()},
                         {"Lange weg": False, "Kurz weg": True, "Kaputtes Datum": False, "Normal": False})
        self.assertTrue(liste["regeln"]["Lange weg"]["freigegeben"])         # die Vorlage bleibt unveraendert
        self.assertEqual(rg.erwartete_regeln(gilt)["XAUUSD"], ["Kurz weg"])
        # Genau am 45. Tag gilt sie noch, am 46. nicht mehr
        self.assertEqual(rg.verfallene_freigaben({"regeln": {"x": liste["regeln"]["Kurz weg"]}},
                                                 dt.date(2026, 12, 16)), [])
        self.assertEqual(rg.verfallene_freigaben({"regeln": {"x": liste["regeln"]["Kurz weg"]}},
                                                 dt.date(2026, 12, 17)), ["x"])
        self.assertEqual(rg.tage_seit("2026-11-01T10:00", heute), 19)
        self.assertIsNone(rg.tage_seit(None, heute))

    def test_nie_investierte_regel_senkt_die_huerde_nicht(self):
        regeln, _ = rg._grundregel(True)
        kurse = regeln[0].daten

        def nie(daten, params):                      # Regel mit grossem Gitter, die nie investiert
            return pd.DataFrame({"GLD": 0.0}, index=daten["GLD"].index)
        leer = rg.Regel("SMA 200 (nie)", "Grundregel", "GLD", nie, [{"x": i} for i in range(40)], {"x": 0}, kurse)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            ohne = self._echter_lauf(d, [], regeln)
            mit = self._echter_lauf(d, [], regeln + [leer])
            self.assertEqual(mit["versuche_gezaehlt"], ohne["versuche_gezaehlt"] + 40)
            self.assertGreaterEqual(mit["deflated_huerde"], ohne["deflated_huerde"])
            self.assertNotIn("ist seit dem letzten Gesamt-Lauf gesunken",
                             (d / "regeln_bericht.txt").read_text(encoding="utf-8"))

    def test_teil_lauf_aendert_die_freigabe_nicht(self):
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._echter_lauf(d, [], regeln)
            vorher = (d / "f.json").read_text(encoding="utf-8")
            (d / "f.json").write_text(vorher.replace('"kuenstlich": false', '"kuenstlich": false, "marke": 1'),
                                      encoding="utf-8")
            self._echter_lauf(d, ["--nur", "Grundregel"], regeln)
            self.assertIn('"marke": 1', (d / "f.json").read_text(encoding="utf-8"))   # nicht ueberschrieben
            self.assertTrue((d / "regeln_bericht_teil.txt").exists())

    def test_geschrumpftes_versuchsbuch_gibt_nichts_frei(self):
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._echter_lauf(d, [], regeln)
            for datei in d.glob("versuchsbuch*.json"):                    # jemand loescht Buch UND Sicherung
                datei.unlink()
            alt_min = rp.MIN_PUNKTE
            rp.MIN_PUNKTE = 0                        # die fuenf Pruefungen wuerden jetzt JEDE Regel freigeben
            try:
                for lauf in (1, 2, 3):               # die Sperre haelt nicht nur einen Lauf, sondern dauerhaft
                    inhalt = self._echter_lauf(d, [], regeln[:1])         # nur noch 3 statt 6 Varianten
                    bericht = (d / "regeln_bericht.txt").read_text(encoding="utf-8")
                    self.assertIn("ACHTUNG: Das Versuchsbuch", bericht, f"Lauf {lauf}")
                    self.assertEqual(inhalt["versuche_gezaehlt"], 6, f"Lauf {lauf}")
                    self.assertFalse(any(e["freigegeben"] for e in inhalt["regeln"].values()), f"Lauf {lauf}")
                # Kommen die fehlenden Varianten zurueck, ist das Buch wieder vollstaendig
                inhalt = self._echter_lauf(d, [], regeln)
                self.assertNotIn("ACHTUNG: Das Versuchsbuch",
                                 (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
                self.assertTrue(all(e["freigegeben"] for e in inhalt["regeln"].values()))
            finally:
                rp.MIN_PUNKTE = alt_min

    def test_geloeschtes_buch_kommt_aus_der_sicherung_zurueck(self):
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._echter_lauf(d, [], regeln)
            self.assertTrue((d / "versuchsbuch_sicherung.json").exists())
            (d / rp.VERSUCHSBUCH).unlink()                                # nur das Buch selbst ist weg
            inhalt = self._echter_lauf(d, [], regeln[:1])
            bericht = (d / "regeln_bericht.txt").read_text(encoding="utf-8")
            self.assertIn("wiederhergestellt", bericht)
            self.assertNotIn("ACHTUNG: Das Versuchsbuch", bericht)
            self.assertEqual(inhalt["versuche_gezaehlt"], 6)              # nichts vergessen
            self.assertEqual(len(v.Versuchsbuch(d / rp.VERSUCHSBUCH)), 6)

    @staticmethod
    def _eigene_regel(kurse, tage: int, name="SMA 200 (meine Idee)", gitter=None):
        """Eine Regel, deren CODE sich mit 'tage' aendert, waehrend Name und Gitter gleich bleiben."""
        def strategie(daten, params):
            close = daten["GLD"]["Close"]
            return pd.DataFrame({"GLD": (close > close.rolling(tage).mean()).astype(float)})
        gitter = gitter or [{"x": 0}]
        return rg.Regel(name, "Grundregel", "GLD", strategie, gitter, gitter[0], kurse)

    def test_umbau_unter_gleichem_namen_zaehlt_als_neuer_versuch(self):
        """Fund der zweiten Gegenpruefung (mittel): Acht Umbauten derselben Regel ergaben im Buch EINEN
        Eintrag, die Zahl der Versuche blieb gleich. Genau so probiert man in der Praxis am meisten."""
        regeln, _ = rg._grundregel(True)
        kurse = regeln[0].daten
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            erster = self._echter_lauf(d, [], regeln + [self._eigene_regel(kurse, 200)])
            self.assertEqual(erster["versuche_gezaehlt"], 7)
            gleich = self._echter_lauf(d, [], regeln + [self._eigene_regel(kurse, 200)])
            self.assertEqual(gleich["versuche_gezaehlt"], 7)              # nichts umgebaut: kein neuer Versuch
            self.assertNotIn("rechnen in vergangenen Jahren anders",
                             (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
            for nummer, tage in enumerate((20, 60, 120), start=1):        # anderer Code, gleicher Name
                inhalt = self._echter_lauf(d, [], regeln + [self._eigene_regel(kurse, tage)])
                self.assertEqual(inhalt["versuche_gezaehlt"], 7 + nummer)
                self.assertIn("1 Variante(n) rechnen in vergangenen Jahren anders",
                              (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
            buch = v.Versuchsbuch(d / rp.VERSUCHSBUCH)
            staende = [k for k in buch.varianten if k.startswith("SMA 200 (meine Idee)")]
            self.assertEqual(len(staende), 4)                             # frueher: 1
            self.assertEqual(len(set(buch.regeln())), 2 + 4)              # jeder Stand zaehlt als eigene Regel

    def test_gesamt_lauf_mit_alten_zusatzdaten(self):
        """Zusatzdaten, die nach dem Holdout-Beginn enden, stoeren die fuenf Pruefungen nicht: Die Regel wird
        geprueft, der Bericht sagt aber, dass sie abends so nicht mitstimmt. Enden sie VOR dem Ende der
        Entwicklungsdaten, wird nicht geprueft, und eine bestehende Freigabe bleibt vorerst stehen."""
        regeln, _ = rg._grundregel(True)
        gld = next(r for r in regeln if r.ziel == "GLD")
        ende = gld.daten["GLD"].index[-1]
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            gld.staende = [rg.DatenStand("Makro-Zahlen von FRED", ende - pd.Timedelta(days=60), 5,
                                         "python makro_starten.py --neu-laden")]
            inhalt = self._echter_lauf(d, [], [gld])
            bericht = (d / "regeln_bericht.txt").read_text(encoding="utf-8")
            self.assertIn("pruefungen", inhalt["regeln"][gld.name])               # wirklich geprueft
            self.assertIn("HINWEIS: Zusatzdaten nicht aktuell (Makro-Zahlen von FRED: Stand", bericht)
            self.assertIn("Erneuern: python makro_starten.py --neu-laden", bericht)
            # Jetzt enden sie zehn Jahre frueher, und die Regel war bisher freigegeben
            liste = json.loads((d / "f.json").read_text(encoding="utf-8"))
            liste["regeln"][gld.name].update(freigegeben=True, punkte=5, urteil="5/5 -> FREIGEGEBEN fuer Paper Trading")
            (d / "f.json").write_text(json.dumps(liste), encoding="utf-8")
            gld.staende = [rg.DatenStand("Makro-Zahlen von FRED", ende - pd.Timedelta(days=3650), 5, "neu laden")]
            inhalt = self._echter_lauf(d, [], [gld])
            e = inhalt["regeln"][gld.name]
            self.assertTrue(e["freigegeben"])                                     # nicht still entzogen
            self.assertIn("nicht neu geprueft seit", e["urteil"])
            self.assertIn("Zusatzdaten zu alt", e["urteil"])
            self.assertIn("enden vor dem Ende der Entwicklungsdaten",
                          (d / "regeln_bericht.txt").read_text(encoding="utf-8"))

    def test_neue_versuche_senken_die_huerde_nicht(self):
        """Fund (mittel): Die Huerde konnte sinken, und im selben Lauf wurde mit der niedrigeren Huerde
        freigegeben. Jetzt gilt ihr bisheriger Hoechstwert, auch im Teil-Lauf."""
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            erster = self._echter_lauf(d, [], regeln)
            stand = json.loads((d / rp.STAND).read_text(encoding="utf-8"))
            self.assertEqual((stand["anzahl"], len(stand["schluessel"])), (6, 6))
            self.assertAlmostEqual(stand["huerde"], erster["huerde_berechnet"], places=3)
            stand["huerde"] = 2.5                                          # so hoch war sie schon einmal
            (d / rp.STAND).write_text(json.dumps(stand), encoding="utf-8")
            alt_min = rp.MIN_PUNKTE
            for argv in ([], ["--nur", "Grundregel"]):
                with self.subTest(argv=argv):
                    inhalt = self._echter_lauf(d, argv, regeln)
                    self.assertEqual(inhalt["deflated_huerde"], 2.5)
                    self.assertLess(inhalt["huerde_berechnet"], 2.5)
                    for e in inhalt["regeln"].values():
                        self.assertFalse(e["pruefungen"]["deflated_sharpe"])
                        self.assertGreater(e["werte"]["sharpe_noetig"], 2.5)
                    name = "regeln_bericht_teil.txt" if argv else "regeln_bericht.txt"
                    self.assertIn("bisherigen", (d / name).read_text(encoding="utf-8"))
                    self.assertEqual(json.loads((d / rp.STAND).read_text(encoding="utf-8"))["huerde"], 2.5)
            self.assertEqual(rp.MIN_PUNKTE, alt_min)

    def test_teil_lauf_schreibt_den_stand_fort_und_die_luecke_faellt_spaeter_auf(self):
        """Fund (mittel), Luecke 1: Ein Teil-Lauf trug Varianten ins Buch ein, der Hoechststand stand aber
        nur in der Freigabe-Liste. Gingen Buch und Sicherung danach verloren, merkte es kein Lauf."""
        regeln, _ = rg._grundregel(True)
        kurse = regeln[0].daten
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._echter_lauf(d, [], regeln)                              # 6 Varianten
            extra = self._eigene_regel(kurse, 100, "SMA 200 (Teil)", [{"x": i} for i in range(4)])
            self._echter_lauf(d, ["--nur", "Grundregel"], [extra])        # Teil-Lauf: 4 weitere
            self.assertEqual(len(json.loads((d / rp.STAND).read_text(encoding="utf-8"))["schluessel"]), 10)
            for datei in d.glob("versuchsbuch*.json"):                    # Buch UND Sicherung weg
                datei.unlink()
            inhalt = self._echter_lauf(d, [], regeln)                     # wieder 6: dieselbe Zahl wie in der Liste
            bericht = (d / "regeln_bericht.txt").read_text(encoding="utf-8")
            self.assertIn("ACHTUNG: Das Versuchsbuch ist unvollstaendig. Im Versuchsbuch fehlen 4 Varianten", bericht)
            self.assertIn(f"{rp.STAND} umbenennen", bericht)
            self.assertIn("NICHT loeschen", bericht)

    def test_luecke_im_buch_laesst_sich_nicht_mit_anderen_varianten_auffuellen(self):
        """Luecke 2: Die Sperre loeste sich von selbst, sobald irgendwelche neuen Varianten die Zahl wieder
        auffuellten. Luecke 3: Mit einer beschaedigten Freigabe-Liste war sie ohne Hinweis weg."""
        regeln, _ = rg._grundregel(True)
        kurse = regeln[0].daten
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._echter_lauf(d, [], regeln)                              # 6 Varianten
            for datei in d.glob("versuchsbuch*.json"):
                datei.unlink()
            gross = self._eigene_regel(kurse, 100, "SMA 200 (gross)", [{"x": i} for i in range(9)])
            alt_min = rp.MIN_PUNKTE
            rp.MIN_PUNKTE = 0                        # die fuenf Pruefungen wuerden jetzt JEDE Regel freigeben
            try:
                inhalt = self._echter_lauf(d, [], regeln[:1] + [gross])   # 3 + 9 = 12 Varianten: mehr als vorher
                self.assertIn("fehlen 3 Varianten", (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
                self.assertFalse(any(e["freigegeben"] for e in inhalt["regeln"].values()))
                (d / "f.json").write_text('{"geprueft_am": "2026-11-19T22:40", "regeln": {"SMA 200 (GL',
                                          encoding="utf-8")                # Freigabe-Liste beschaedigt
                inhalt = self._echter_lauf(d, [], regeln[:1] + [gross])
                self.assertIn("fehlen 3 Varianten", (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
                self.assertFalse(any(e["freigegeben"] for e in inhalt["regeln"].values()))
                # Der bewusste Neuanfang: den Stand umbenennen. Die Freigabe-Liste bleibt liegen.
                (d / rp.STAND).rename(d / ("alt_" + rp.STAND))
                inhalt = self._echter_lauf(d, [], regeln[:1] + [gross])
                self.assertNotIn("ACHTUNG: Das Versuchsbuch", (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
                self.assertTrue(all(e["freigegeben"] for e in inhalt["regeln"].values()))
            finally:
                rp.MIN_PUNKTE = alt_min

    def test_beschaedigter_stand_gibt_nichts_frei(self):
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._echter_lauf(d, [], regeln)
            (d / rp.STAND).write_text("{halb", encoding="utf-8")
            alt_min = rp.MIN_PUNKTE
            rp.MIN_PUNKTE = 0
            try:
                inhalt = self._echter_lauf(d, [], regeln)
            finally:
                rp.MIN_PUNKTE = alt_min
            self.assertFalse(any(e["freigegeben"] for e in inhalt["regeln"].values()))
            self.assertIn(f"{rp.STAND} ist nicht lesbar", (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
            self.assertEqual((d / rp.STAND).read_text(encoding="utf-8"), "{halb")     # nicht still ersetzt

    def test_liste_aus_einem_aelteren_lauf_haelt_die_sperre(self):
        """Vor dem 20.11.2026 stand der Hoechststand nur in der Freigabe-Liste. Der erste Lauf mit dem
        neuen Programm uebernimmt ihn von dort."""
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "f.json").write_text(json.dumps({"geprueft_am": "2026-11-19T22:40", "kuenstlich": False,
                                                  "versuche_gezaehlt": 9, "deflated_huerde": 3.0, "regeln": {}}),
                                      encoding="utf-8")
            inhalt = self._echter_lauf(d, [], regeln)                     # nur 6 Varianten
            self.assertIn("nur 6 Varianten, es waren aber schon einmal 9",
                          (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
            self.assertEqual((inhalt["versuche_gezaehlt"], inhalt["deflated_huerde"]), (9, 3.0))
            self.assertEqual(json.loads((d / rp.STAND).read_text(encoding="utf-8"))["anzahl"], 9)

    def test_buch_und_sicherung_kaputt_bricht_mit_klarer_meldung_ab(self):
        """Fund (niedrig): Der Gesamt-Lauf endete mit einem rohen ValueError."""
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / rp.VERSUCHSBUCH).write_text("{kaputt", encoding="utf-8")
            (d / "versuchsbuch_sicherung.json").write_text("{kaputt", encoding="utf-8")
            with self.assertRaises(SystemExit) as ex:
                self._echter_lauf(d, [], regeln)
            self.assertIn("nichts geprueft und nichts gespeichert", str(ex.exception))
            self.assertIn("versuchsbuch.json UND versuchsbuch_sicherung.json umbenennen", str(ex.exception))
            self.assertFalse((d / "f.json").exists())

    def test_beschaedigte_freigabe_liste_wird_erklaert_und_neu_geschrieben(self):
        regeln, _ = rg._grundregel(True)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._echter_lauf(d, [], regeln)
            (d / "f.json").write_text('{"geprueft_am": "2026-11-19T22:40", "regeln": {"SMA 200 (GL',
                                      encoding="utf-8")            # halbe Datei
            with self.assertRaises(ValueError) as ex:
                rg.freigabe_laden(d / "f.json")
            self.assertIn("beschaedigt", str(ex.exception))
            self.assertIn("regeln_pruefen.py", str(ex.exception))
            # Die Tuer zum Holdout bleibt zu, weil die Liste beschaedigt ist. Bis zum 22.11.2026 lief dieser Aufruf
            # gegen den Projektordner: Auf dem Laptop haette er den echten Holdout geoeffnet, wenn SMA 200 (GLD) dort
            # freigegeben ist (Fund der Gegenpruefung). Jetzt auf d umgeleitet, und sammeln darf nie gefragt werden.
            with mock.patch.object(rg, "ORDNER", d), mock.patch.object(rg, "FREIGABE_DATEI", d / "f.json"), \
                    mock.patch.object(rg, "sammeln", side_effect=AssertionError("der Holdout darf hier nicht rechnen")):
                self.assertIsNone(rp.holdout_oeffnen("SMA 200 (GLD)", eingabe=lambda frage: "OEFFNEN"))
            self.assertIn("f.json ist beschaedigt", "\n".join(rp.bericht))
            self.assertFalse((d / rg.TRESOR).exists())
            self._echter_lauf(d, [], regeln)                              # der Gesamt-Lauf repariert sie
            self.assertIn("beschaedigt", (d / "regeln_bericht.txt").read_text(encoding="utf-8"))
            self.assertEqual(len(rg.freigabe_laden(d / "f.json")["regeln"]), 2)
            self.assertEqual(list(d.glob("*.neu")), [])                   # keine Zwischendatei bleibt liegen

    def test_demo_teil_lauf_meldet_kein_geloeschtes_buch(self):
        with tempfile.TemporaryDirectory() as d:
            alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO
            rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = Path(d), Path(d) / "f.json", Path(d) / "f_demo.json"
            try:
                rp.main(["--demo", "--nur", "Grundregel", "Kombination", "--zufall", "10"])   # 7 Varianten
                rp.main(["--demo", "--nur", "Grundregel", "--zufall", "10"])                  # 6 Varianten
            finally:
                rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = alt
            self.assertNotIn("ACHTUNG: Das Versuchsbuch",
                             (Path(d) / "regeln_bericht_demo.txt").read_text(encoding="utf-8"))

    def test_urteil_ohne_vollstaendiges_buch_keine_freigabe(self):
        import numpy as np
        index = pd.bdate_range("2012-01-02", periods=252 * 8)
        oos = pd.Series(np.random.default_rng(3).normal(0.002, 0.01, len(index)), index=index)   # Sharpe um 3
        e = {"bereich": "Test", "ziel": "X", "mt5": None, "_oos": oos,
             "werte": {"wf_bestanden": True, "sharpe_kosten_x2": 1.0, "sharpe_oos": 3.0, "sharpe_halten": 0.5,
                       "zufall_p": 0.01}}
        sharpes = [0.1, -0.2, 0.3, 0.0]
        frei = rp.urteil({**e, "werte": dict(e["werte"])}, sharpes)
        self.assertTrue(frei["freigegeben"])
        self.assertLess(frei["werte"]["sharpe_noetig"], 3.0)
        gesperrt = rp.urteil({**e, "werte": dict(e["werte"])}, sharpes, freigabe_erlaubt=False)
        self.assertEqual(gesperrt["punkte"], 5)
        self.assertFalse(gesperrt["freigegeben"])
        self.assertIn("Versuchsbuch", gesperrt["urteil"])

    def test_pruefung_2_und_4_messen_die_gehandelte_spur_nicht_den_standard(self):
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)     # Seed 4: Halten bringt Gewinn

        def schalter(daten, params):                 # an=1: immer investiert, an=0: nie investiert
            return pd.DataFrame({"GLD": float(params["an"])}, index=daten["GLD"].index)
        # Der Standard-Parameter investiert NIE. Der Walk-Forward waehlt aber an=1, und das wird gehandelt.
        r = rg.Regel("Schalter", "Test", "GLD", schalter, [{"an": 0}, {"an": 1}], {"an": 0}, kurse)
        e = rp.pruefe(r, v.Versuchsbuch(), 20)
        self.assertEqual(e["params"], {"an": 1})
        entw, _ = v.teile_holdout(kurse, rp.HOLDOUT_ANTEIL)
        von, bis = e["_oos"].index[0], e["_oos"].index[-1]
        halten2 = v.simuliere(entw, schalter(entw, {"an": 1}), rp.KOSTEN.mal(2)).renditen.loc[von:bis]
        # Frueher stand hier 0,00 (der Standard investiert nie), obwohl an=1 gehandelt worden waere
        self.assertGreater(e["werte"]["sharpe_kosten_x2"], 0.1)
        self.assertAlmostEqual(e["werte"]["sharpe_kosten_x2"], v.sharpe(halten2), delta=0.02)
        self.assertEqual(e["werte"]["zufall_p"], 1.0)        # immer investiert: Timing kann kein Zufall schlagen

    def test_fenster_richten_sich_nach_den_tagen_nach_dem_vorlauf(self):
        def halten(daten, params):
            return pd.DataFrame({"GLD": 1.0}, index=daten["GLD"].index)

        def regel(tage_gesamt, vorlauf):
            kurse = demo_daten(["GLD"], "2005-01-03", tage=tage_gesamt, seed=4)
            return rg.Regel("Lang", "Test", "GLD", halten, [{}], {}, kurse, vorlauf=vorlauf)
        # 7,1 Jahre Entwicklungsdaten, Vorlauf 756 Tage: 4 Jahre Training passen nicht, 2 Jahre schon
        e = rp.pruefe(regel(int(7.1 * 252 / 0.8), 756), v.Versuchsbuch(), 10)
        self.assertIn("werte", e)
        self.assertEqual(len(e["_oos"]), 2 * 252)
        # 4,0 Jahre und Vorlauf 260: kein Fenster passt -> klare Auskunft statt Fehlermeldung
        e = rp.pruefe(regel(int(4.01 * 252 / 0.8), 260), v.Versuchsbuch(), 10)
        self.assertEqual(e["urteil"], "zu wenig Daten")

    def test_ein_tag_mehr_daten_kostet_keine_testjahre(self):
        """Fund der zweiten Gegenpruefung: Ab 7 Jahren Entwicklungsdaten wurde mit 4 statt 2 Jahren gelernt.
        Mit 1763 Entwicklungstagen gab es 3 Testjahre, mit 1764 nur noch eines."""
        vor = 0
        for nutzbar in range(600, 6000):                     # mehr Daten -> nie weniger Testjahre
            n = rp.zahl_testjahre(nutzbar)
            self.assertGreaterEqual(n, vor, nutzbar)
            vor = n
        self.assertEqual([rp.lern_jahre(j * 252) for j in (3, 5, 6, 7, 8, 20)], [2, 2, 3, 3, 4, 4])
        self.assertEqual((rp.lern_jahre(6 * 252 - 1), rp.lern_jahre(8 * 252 - 1)), (2, 3))
        self.assertEqual([rp.zahl_testjahre(n) for n in (755, 756, 1511, 1512, 2015, 2016)], [0, 1, 3, 3, 4, 4])

        def halten(daten, params):
            return pd.DataFrame({"GLD": 1.0}, index=daten["GLD"].index)

        def lauf(tage_gesamt):                               # Vorlauf 300 wie im Fund
            kurse = demo_daten(["GLD"], "2005-01-03", tage=tage_gesamt, seed=4)
            self.assertEqual(len(v.teile_holdout(kurse, rp.HOLDOUT_ANTEIL)[0]["GLD"]), int(tage_gesamt * 0.8))
            rp.bericht.clear()
            e = rp.pruefe(rg.Regel("Grenze", "Test", "GLD", halten, [{}], {}, kurse, vorlauf=300),
                          v.Versuchsbuch(), 10)
            return e, "\n".join(rp.bericht)
        for tage_gesamt in (2204, 2205):                     # 1763 und 1764 Entwicklungstage
            e, text = lauf(tage_gesamt)
            self.assertEqual((e["werte"]["lernjahre"], e["werte"]["testjahre"], len(e["_oos"])), (2, 3, 3 * 252))
            self.assertIn("(2 Jahre lernen, 1 testen, 3 Testjahre)", text)
            self.assertNotIn("ACHTUNG: nur", text)
        # Wenige Testjahre stehen im Bericht: 1100 Entwicklungstage, davon 800 nach dem Vorlauf -> ein Testjahr
        e, text = lauf(1375)
        self.assertEqual(e["werte"]["testjahre"], 1)
        self.assertIn("(2 Jahre lernen, 1 testen, 1 Testjahr)", text)
        self.assertIn("ACHTUNG: nur 1 Testjahr. Alle fuenf Pruefungen stuetzen sich auf 252 Tage.", text)

    def test_blick_in_die_zukunft_faellt_durch(self):
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)

        def betrug(daten, params):                  # kennt den Kurs von morgen
            c = daten["GLD"]["Close"]
            return pd.DataFrame({"GLD": (c.shift(-1) > c).astype(float)}, index=c.index)
        r = rg.Regel("Betrug", "Test", "GLD", betrug, [{}], {}, kurse)
        e = rp.pruefe(r, v.Versuchsbuch(), 10)
        self.assertFalse(e["freigegeben"])
        self.assertIn("Zukunft", e["urteil"])

    def test_blick_in_die_zukunft_in_nur_einer_variante_des_gitters_faellt_durch(self):
        """Fund der zweiten Gegenpruefung: Der Check lief nur mit den Standard-Parametern. Schaut eine ANDERE
        Variante in die Zukunft, waehlt der Walk-Forward genau sie (bester Sharpe) und sie wurde freigegeben."""
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)

        def glatt(daten, params):                    # Fenster um den Tag herum: bei 1 harmlos, bei 5 zwei Tage voraus
            c = daten["GLD"]["Close"]
            mitte = c.rolling(params["glaetten"], center=True, min_periods=1).mean()
            return pd.DataFrame({"GLD": (mitte > c.shift(1)).astype(float)}, index=c.index)
        gitter = [{"glaetten": 1}, {"glaetten": 5}]
        r = rg.Regel("Glaetten", "Test", "GLD", glatt, gitter, {"glaetten": 1}, kurse)
        entw, _ = v.teile_holdout(kurse, rp.HOLDOUT_ANTEIL)
        self.assertEqual(v.pruefe_lookahead(glatt, entw, r.standard), [])        # der Standard allein ist sauber
        self.assertEqual(rp.lookahead_varianten(r), gitter)
        e = rp.pruefe(r, v.Versuchsbuch(), 10)
        self.assertEqual(e["urteil"], "durchgefallen: Blick in die Zukunft")
        self.assertFalse(e["freigegeben"])
        # Ein Standard, der nicht im Gitter steht, wird zusaetzlich geprueft
        r.standard = {"glaetten": 3}
        self.assertEqual(rp.lookahead_varianten(r), [{"glaetten": 3}, *gitter])

    def test_bericht_nennt_wie_viele_tage_verglichen_wurden(self):
        regel = rg._grundregel(True)[0][0]
        rp.bericht.clear()
        rp.pruefe(regel, v.Versuchsbuch(), 10, seed=7)
        zeile = next(z for z in rp.bericht if "Kein Blick in die Zukunft" in z)
        self.assertIn("3 Varianten, zusammen 600 Tage verglichen, Startwert 7", zeile)

    def _regel_mit_fertigem_merkmal(self, kennt_zukunft: bool, mit_bau_check: bool) -> rg.Regel:
        """Gebaut wie der Konflikt-Index: Das Merkmal wird VOR der Pruefung aus 'Rohdaten' gerechnet und
        steckt fertig in der Strategie. Die Rohdaten sind hier die Kurse selbst."""
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)
        close = kurse["GLD"]["Close"]

        def merkmal(roh: pd.Series) -> pd.Series:
            if kennt_zukunft:
                return (roh.shift(-3) / roh - 1).reindex(close.index)   # die Rendite der NAECHSTEN drei Tage
            return (roh / roh.shift(3) - 1).reindex(close.index)        # ehrlich: die der letzten drei Tage
        fertig = merkmal(close)

        def strategie(daten, params):                # kuerzt jemand 'daten', aendert das am Merkmal nichts
            index = daten["GLD"].index
            return pd.DataFrame({"GLD": (fertig.reindex(index) > 0).astype(float)}, index=index)

        def bau_check():
            return v.pruefe_bau(lambda t: fertig if t is None else merkmal(close.loc[:t]))
        return rg.Regel("Fertiges Merkmal", "Test", "GLD", strategie, [{}], {}, kurse,
                        bau_check=bau_check if mit_bau_check else None)

    def test_vorab_gebautes_merkmal_braucht_einen_bau_check(self):
        # Der alte Check allein sieht den Betrug nicht: Er kuerzt nur die Kurse
        r = self._regel_mit_fertigem_merkmal(kennt_zukunft=True, mit_bau_check=False)
        self.assertEqual(v.pruefe_lookahead(r.strategie, r.daten, {}), [])
        buch = v.Versuchsbuch()
        e = rp.pruefe(r, buch, 10)
        self.assertEqual(e["urteil"], "nicht geprueft: Bau-Check fehlt")
        self.assertFalse(e["freigegeben"])
        self.assertNotIn("werte", e)                 # nichts gerechnet ...
        self.assertEqual(len(buch), 0)               # ... und nichts ins Versuchsbuch geschrieben

    def test_auch_andere_verpackungen_brauchen_einen_bau_check(self):
        # Fund der zweiten Gegenpruefung: Dasselbe Merkmal als Liste von Tagen kam frueher durch den Melder
        # und wurde mit 5/5 freigegeben. Der Blick-in-die-Zukunft-Check allein sieht es nicht.
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)
        close, offen = kurse["GLD"]["Close"], kurse["GLD"]["Open"]
        gute_tage = set(close.index[(close.shift(-1) > offen.shift(-1)).values])     # kennt den naechsten Tag

        def strategie(daten, params):
            index = daten["GLD"].index
            return pd.DataFrame({"GLD": [float(t in gute_tage) for t in index]}, index=index)
        r = rg.Regel("Tageliste", "Test", "GLD", strategie, [{}], {}, kurse)
        self.assertEqual(v.pruefe_lookahead(r.strategie, r.daten, {}), [])
        rp.bericht.clear()
        buch = v.Versuchsbuch()
        e = rp.pruefe(r, buch, 10)
        self.assertEqual(e["urteil"], "nicht geprueft: Bau-Check fehlt")
        self.assertEqual(len(buch), 0)
        self.assertTrue(any("Variable 'gute_tage': set mit" in z for z in rp.bericht), rp.bericht[-6:])

    def test_regel_die_beim_rechnen_eine_datei_liest_braucht_einen_bau_check(self):
        # Sie traegt nichts bei sich. Die Datei bleibt aber gleich, wenn der Check die Kurse kuerzt
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)
        close = kurse["GLD"]["Close"]
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "merkmal.csv"
            (close.shift(-3) / close - 1).rename("m").to_csv(datei)      # die Rendite der NAECHSTEN drei Tage

            def strategie(daten, params):
                m = pd.read_csv(datei, index_col=0, parse_dates=True)["m"]
                index = daten["GLD"].index
                return pd.DataFrame({"GLD": (m.reindex(index) > 0).astype(float)}, index=index)
            r = rg.Regel("Liest Datei", "Test", "GLD", strategie, [{}], {}, kurse, lookahead_stichproben=20)
            self.assertEqual(v.fertige_daten(r.strategie), [])
            self.assertEqual(v.pruefe_lookahead(r.strategie, r.daten, {}, stichproben=20), [])
            rp.bericht.clear()
            e = rp.pruefe(r, v.Versuchsbuch(), 10)
        self.assertEqual(e["urteil"], "nicht geprueft: Bau-Check fehlt")
        self.assertTrue(any("liest beim Rechnen die Datei" in z and "merkmal.csv" in z for z in rp.bericht),
                        rp.bericht[-6:])

    def test_fertiges_merkmal_als_tabelle_in_daten_bekommt_einen_hinweis(self):
        # Fund der kleinen Gegenpruefung (20.11.2026), ehrlich festgehalten: Liegt ein fertig gerechnetes Merkmal
        # als eigene Tabelle in 'daten', schneidet der Check sie nur am Stichtag ab. Der Wert fuer den Tag bleibt
        # derselbe, auch wenn er die Zukunft kennt. Erkennen kann das nur ein Bau-Check. Die Pruefung sagt
        # deshalb wenigstens dazu, welche Tabellen sie nur gekuerzt hat.
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)
        close = kurse["GLD"]["Close"]
        merkmal = pd.DataFrame({"wert": close.shift(-3) / close - 1})        # die Rendite der NAECHSTEN drei Tage

        def strategie(daten, params):
            index = daten["GLD"].index
            return pd.DataFrame({"GLD": (daten["merkmal"]["wert"].reindex(index) > 0).astype(float)}, index=index)
        r = rg.Regel("Merkmal in daten", "Test", "GLD", strategie, [{}], {}, {**kurse, "merkmal": merkmal},
                     lookahead_stichproben=20)
        self.assertEqual(rp.zusatz_tabellen(r), ["merkmal"])
        self.assertEqual(v.pruefe_lookahead(r.strategie, r.daten, {}, stichproben=20), [])   # der Check sieht nichts
        self.assertEqual(v.fertige_daten(r.strategie), [])                   # und der Melder schaut nicht in 'daten'
        rp.bericht.clear()
        e = rp.pruefe(r, v.Versuchsbuch(), 10)
        self.assertIn("werte", e)                                            # die Regel wird ganz normal geprueft
        self.assertTrue(any("Hinweis: Neben Kursen liest die Regel auch 'merkmal'" in z for z in rp.bericht),
                        rp.bericht[:8])
        self.assertTrue(any("sieht nur ein Bau-Check" in z for z in rp.bericht))
        # Das einzige, woran so ein Fehler noch auffaellt: Das Ergebnis ist zu schoen, um wahr zu sein
        self.assertGreater(e["werte"]["sharpe_oos"], rp.SHARPE_ZU_SCHOEN)
        self.assertTrue(any("WARNUNG: Ein Sharpe von" in z and "zu schoen, um wahr zu sein" in z for z in rp.bericht))
        # Eine Regel, die nur Kurse liest, bekommt den Hinweis nicht, und eine mit normalem Sharpe keine Warnung
        grundregel = rg._grundregel(True)[0][0]
        self.assertEqual(rp.zusatz_tabellen(grundregel), [])
        rp.bericht.clear()
        rp.pruefe(grundregel, v.Versuchsbuch(), 10)
        self.assertFalse(any("Neben Kursen" in z or "zu schoen" in z for z in rp.bericht))

    def test_bau_check_findet_merkmal_das_die_zukunft_kennt(self):
        e = rp.pruefe(self._regel_mit_fertigem_merkmal(kennt_zukunft=True, mit_bau_check=True), v.Versuchsbuch(), 10)
        self.assertEqual(e["urteil"], "durchgefallen: Blick in die Zukunft")
        self.assertNotIn("werte", e)
        # Dasselbe Merkmal ehrlich gebaut kommt durch den Check und wird ganz normal geprueft
        e = rp.pruefe(self._regel_mit_fertigem_merkmal(kennt_zukunft=False, mit_bau_check=True), v.Versuchsbuch(), 10)
        self.assertIn("werte", e)

    def test_konflikt_index_laesst_sich_aus_den_rohdaten_von_damals_nachbauen(self):
        regeln, _ = rg._konflikt(True)
        self.assertIn("Konflikt-Index", regeln[0].daten)
        self.assertFalse(v.traegt_fertige_daten(regeln[0].strategie))
        self.assertEqual(regeln[0].bau_check(), [])

    def test_makro_score_laesst_sich_aus_dem_archiv_von_damals_nachbauen(self):
        import makro_demo
        import makro_signale as ms
        import makro_starten as mst_start

        def kleines_archiv(demo, neu_laden, **mehr):   # sechs Jahre reichen und rechnen schnell
            return (makro_demo.demo_makro(start="2015-01-01", ende="2020-12-01"),
                    demo_daten([mst_start.TICKER], "2015-06-01", tage=1400, seed=11))
        alt, echt = mst_start.lade, ms.revisions_signal
        mst_start.lade = kleines_archiv
        try:
            regel = rg._makro(True)[0][0]
            self.assertIn("Makro-Scores", regel.daten)
            self.assertFalse(v.traegt_fertige_daten(regel.strategie))
            self.assertEqual(regel.bau_check(), [])
            # Jetzt mit Absicht einen Fehler in ein Merkmal bauen: Es kennt die Revisionen der naechsten 10 Tage
            ms.revisions_signal = lambda reihe, tage, uhr=None, **k: echt(reihe, tage, uhr, **k).shift(-10)
            regel = rg._makro(True)[0][0]
            alter_check = v.pruefe_lookahead(regel.strategie, regel.daten, regel.standard)
            self.assertEqual(alter_check, [])                    # der alte Check allein ist dafuer blind
            self.assertGreater(len(regel.bau_check()), 0)        # der Bau-Check findet es
        finally:
            mst_start.lade, ms.revisions_signal = alt, echt


def mit_zweitem_filter(daten, params):
    """Eine andere Idee als SMA 200: im langen Aufwaertstrend nur kaufen, wenn der Kurs unter seinen kurzen
    Durchschnitt gefallen ist. Mit kurz=0 ist dieser zweite Filter aus, und es bleibt SMA 200 uebrig."""
    trend = v.sma_strategie(daten, {"sma": 200})
    if not params["kurz"]:
        return trend * params.get("einsatz", 1.0)
    return trend * (1.0 - v.sma_strategie(daten, {"sma": params["kurz"]}))


class TestWetteVergleichen(unittest.TestCase):
    """Was als dieselbe Wette gilt (regeln.wette_vergleichen), an Spuren aus Zufallszahlen."""
    S = 0.95

    def setUp(self):
        zufall = np.random.default_rng(7)
        tage = pd.bdate_range("2005-01-03", periods=1500)
        self.roh = {k: pd.Series(zufall.normal(0, 0.01, len(tage)), index=tage) for k in "ABCDE"}
        self.rauschen = pd.Series(zufall.normal(0, 0.0005, len(tage)), index=tage)

    def spur(self, k, fast=False):
        """Die Spur der Reihe k. fast=True: dieselbe Wette mit etwas Rauschen (Gleichlauf ueber 0,99)."""
        return v.wochen_spur(self.roh[k] + (self.rauschen if fast else 0.0))

    def eintrag(self, geprueft, familie, **mehr):
        return {"strategie": "Alt", "params": {"x": geprueft},
                "spuren": {json.dumps({"x": k}): self.spur(k) for k in familie}, **mehr}

    def urteil(self, gewaehlt, familie, eintrag):
        spuren = {json.dumps({"y": k}): self.spur(k, fast=True) for k in familie}
        return rg.wette_vergleichen(spuren, None if gewaehlt is None else {"y": gewaehlt}, eintrag, self.S)[0]

    def test_gewaehlte_variante_wie_die_gepruefte(self):
        alt = self.eintrag("A", "AC")
        self.assertEqual(self.urteil("A", "AB", alt), "gleich")
        urteil, g = rg.wette_vergleichen({json.dumps({"y": 1}): self.spur("A", fast=True)}, {"y": 1}, alt, self.S)
        self.assertEqual(urteil, "gleich")
        self.assertGreater(g, 0.99)

    def test_einzelne_aehnliche_variante_macht_noch_keine_gleiche_wette(self):
        alt = self.eintrag("C", "ACE")               # geprueft wurde C; A ist nur eine Variante im Gitter
        self.assertEqual(self.urteil("B", "ABD", alt), "anders")     # gewaehlt ist etwas ganz anderes
        self.assertEqual(self.urteil("A", "ABD", alt), "anders")     # gewaehlt wie eine NICHT gepruefte Variante
        self.assertEqual(self.urteil("C", "ABC", alt), "gleich")     # gewaehlt wie die gepruefte

    def test_dieselbe_familie_zaehlt_auch_mit_anderer_gewaehlter_variante(self):
        alt = self.eintrag("C", "ACE")
        self.assertEqual(self.urteil("A", "ACE", alt), "gleich")     # dieselbe Regel, neuer Name, andere Wahl
        self.assertEqual(self.urteil("A", "A", alt), "gleich")       # ein Ausschnitt: nur noch eine Variante
        self.assertEqual(self.urteil("E", "AE", alt), "gleich")
        self.assertEqual(self.urteil("A", "ACEB", alt), "gleich")    # erweitert, aber eine alte Variante gewaehlt
        self.assertEqual(self.urteil("B", "ACEB", alt), "anders")    # erweitert und die NEUE Variante gewaehlt

    def test_unbekannte_variante_zaehlt_vorsichtshalber_wie_jede(self):
        alt = self.eintrag("C", "ACE")
        self.assertEqual(self.urteil(None, "ABD", alt), "anders")    # keine laeuft wie die gepruefte C
        self.assertEqual(self.urteil(None, "CBD", alt), "gleich")    # eine laeuft wie C: koennte die gewaehlte sein
        unsicher = self.eintrag("C", "ACE", variante_unsicher=True)  # nachgebaut, gepruefte Variante unbekannt
        self.assertEqual(self.urteil("A", "ABD", unsicher), "gleich")
        self.assertEqual(self.urteil("B", "ABD", unsicher), "anders")
        nur_eine = {"strategie": "Alt", "params": {"x": "?"}, "spur": self.spur("A")}    # Eintrag mit EINER Spur
        self.assertEqual(self.urteil("A", "AB", nur_eine), "gleich")
        self.assertEqual(self.urteil("B", "AB", nur_eine), "anders")

    def test_varianten_die_nie_etwas_tun_zaehlen_nicht(self):
        nie = v.wochen_spur(self.roh["A"] * 0.0)
        alt = self.eintrag("C", "AC")
        alt["spuren"]['{"x": "nie"}'] = nie
        spuren = {'{"y": "A"}': self.spur("A", fast=True), '{"y": "C"}': self.spur("C", fast=True), '{"y": 0}': nie}
        self.assertEqual(rg.wette_vergleichen(spuren, {"y": "A"}, alt, self.S)[0], "gleich")     # dieselbe Familie
        self.assertEqual(rg.wette_vergleichen({'{"y": 0}': nie}, {"y": 0}, alt, self.S), ("unklar", None))

    def spaet(self, k, ab):
        """Die Spur der Reihe k, wenn ihre Kurse erst ab dem Tag 'ab' da sind: dieselbe Wette, spaeter begonnen.
        Ab Tag 900 bleiben 120 Wochen (vergleichbar), ab Tag 1100 nur 80 (zu wenig fuer einen Vergleich)."""
        return v.wochen_spur((self.roh[k] + self.rauschen).iloc[ab:])

    def test_spaetere_kurse_machen_aus_derselben_regel_keine_andere(self):
        """Fund der kleinen Gegenpruefung (20.11.2026): Fingen die Kurse einer Regel spaeter an, hatten nur ihre
        schnellen Varianten genug gemeinsame Wochen. Die langsamen zaehlten als 'haben keinen Partner', und
        dieselbe Regel unter neuem Namen galt als 'anders', sobald sie eine andere Variante gewaehlt hatte."""
        alt = self.eintrag("C", "ACE")               # geprueft wurde C
        spuren = {'{"y": "A"}': self.spaet("A", 900), '{"y": "C"}': self.spaet("C", 1100),
                  '{"y": "E"}': self.spaet("E", 1100)}
        # Vorbedingungen: Die schnelle Variante A ist vergleichbar und laeuft wie A von damals, C und E nicht
        self.assertGreater(v.gleichlauf(spuren['{"y": "A"}'], self.spur("A")), 0.99)
        self.assertLess(v.gleichlauf(spuren['{"y": "A"}'], self.spur("C")), 0.5)
        for k in "CE":
            for damals in "ACE":
                self.assertIsNone(v.gleichlauf(spuren[json.dumps({"y": k})], self.spur(damals)))
        for gewaehlt in "ACE":                       # egal, welche Variante der Walk-Forward gerade waehlt
            self.assertEqual(rg.wette_vergleichen(spuren, {"y": gewaehlt}, alt, self.S), ("unklar", None))
        # Dasselbe von der anderen Seite: Der ERSTE Blick hatte die spaeten Kurse, die neue Regel hat alle
        spaeter_blick = {"strategie": "Alt", "params": {"x": "A"},
                         "spuren": {'{"x": "A"}': self.spaet("A", 900), '{"x": "C"}': self.spaet("C", 1100)}}
        self.assertEqual(self.urteil("A", "AC", spaeter_blick), "gleich")    # gewaehlt wie die gepruefte
        self.assertEqual(self.urteil("C", "AC", spaeter_blick), "unklar")    # die langsame gewaehlt
        # Eine geerbte Sperre haelt, solange es unklar ist: Aufgehoben wird sie nur bei "anders"
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        tresor = Path(ordner.name) / "tresor.json"
        tresor.write_text(json.dumps([{**alt, "ergebnis": {"tuer": rg.TUER, "bestanden": False}}]), encoding="utf-8")
        self.assertTrue(rg.geerbte_sperre_haelt(tresor, "Alt", spuren, {"y": "A"}, self.S))

    def test_eine_kurze_spur_im_alten_blick_sperrt_nicht_jede_andere_regel(self):
        """Die Kehrseite: 'unklar' darf nicht schon deshalb gelten, weil IRGENDEIN Paar nicht vergleichbar ist.
        Sonst hielte ein einziger Blick, in dessen Gitter eine Variante erst spaet etwas tut, die Tuer fuer
        alle anderen Regeln desselben Marktes zu."""
        alt = self.eintrag("A", "A")                 # geprueft wurde A ...
        alt["spuren"]['{"x": "E"}'] = self.spaet("E", 1100)      # ... im Gitter steht noch E mit kurzer Spur
        self.assertIsNone(v.gleichlauf(self.spur("B", fast=True), alt["spuren"]['{"x": "E"}']))    # Vorbedingung
        # Eine wirklich andere Regel: Ihre gewaehlte Variante B ist mit der geprueften vergleichbar, laeuft
        # anders, und kein Paar laeuft fast gleich. Dass sich B mit E nicht vergleichen laesst, zaehlt nicht
        self.assertEqual(self.urteil("B", "BD", alt), "anders")
        self.assertEqual(self.urteil("D", "BD", alt), "anders")
        # Mit einem Anhaltspunkt (eine ihrer Varianten laeuft wie A von damals) laesst es sich nicht ausschliessen
        self.assertEqual(self.urteil("B", "AB", alt), "unklar")
        # Sind alle Paare vergleichbar, bleibt dieselbe Regel "anders" (eine einzelne aehnliche Variante)
        self.assertEqual(self.urteil("B", "AB", self.eintrag("A", "AE")), "anders")
        # Hat gerade die GEPRUEFTE Variante die kurze Spur, laesst sich ueber keine Regel etwas sagen
        alt["params"] = {"x": "E"}
        self.assertEqual(self.urteil("B", "BD", alt), "unklar")

    def test_ohne_gemeinsame_zeit_ist_es_unklar(self):
        spaet = pd.Series(0.01, index=pd.bdate_range("2012-01-02", periods=600)).mul(
            np.random.default_rng(1).normal(0, 1, 600))
        alt = self.eintrag("A", "AC")
        self.assertEqual(rg.wette_vergleichen({"{}": v.wochen_spur(spaet)}, {}, alt, self.S), ("unklar", None))
        self.assertEqual(rg.wette_vergleichen(None, None, alt, self.S), ("unklar", None))
        self.assertEqual(rg.wette_vergleichen({"{}": self.spur("A")}, {}, {"strategie": "Alt"}, self.S),
                         ("unklar", None))           # ein Eintrag ganz ohne Spuren


class TestHoldoutTuer(unittest.TestCase):
    """Die Schlusspruefung: Der Holdout geht nur ueber regeln_pruefen.py auf, nur fuer freigegebene
    Regeln, nur nach Bestaetigung und nur einmal."""
    NAME = "SMA 200 (GLD)"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln
        rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = self.d, self.d / "f.json", self.d / "f_demo.json"
        self.regeln_setzen(seed=4)

    def tearDown(self):
        rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln = self.alt
        self.tmp.cleanup()

    def regeln_setzen(self, seed, tage=3000):
        self.kurse = demo_daten(["GLD"], "2005-01-03", tage=tage, seed=seed)
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200}, self.kurse)
        self.geladen = []                            # merkt sich, ob ueberhaupt Daten geladen wurden

        def sammeln(demo=False, nur=None):
            self.geladen.append(nur)
            return [regel], []
        rg.sammeln = sammeln

    def freigabe(self, sharpe_test, frei=True, **mehr):
        eintrag = {"bereich": "Grundregel", "ziel": "GLD", "mt5": "XAUUSD", "freigegeben": frei, "punkte": 5,
                   "urteil": "5/5 -> FREIGEGEBEN fuer Paper Trading" if frei else "3/5", "params": {"sma": 200},
                   "werte": {"sharpe_oos": sharpe_test}, **mehr}
        inhalt = {"geprueft_am": "2026-11-19T22:40", "kuenstlich": False, "regeln": {self.NAME: eintrag}}
        (self.d / "f.json").write_text(json.dumps(inhalt), encoding="utf-8")

    def gespeichert(self):
        return json.loads((self.d / "f.json").read_text(encoding="utf-8"))["regeln"][self.NAME]

    def erwartet(self):
        """Unabhaengig nachgerechnet: Sharpe der Regel NUR in den Tagen ab der Holdout-Grenze."""
        _, start = v.teile_holdout(self.kurse, rp.HOLDOUT_ANTEIL)
        r = v.simuliere(self.kurse, v.sma_strategie(self.kurse, {"sma": 200}), rp.KOSTEN).renditen
        return start, r.loc[start:]

    def test_bestanden_bleibt_frei_und_steht_im_tresor(self):
        start, r = self.erwartet()
        self.assertGreater(v.sharpe(r), 0.35)                    # Vorbedingung des Tests (Seed 4: etwa 0,50)
        self.freigabe(sharpe_test=0.6)                           # noetig also 0,30
        h = rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "oeffnen")
        self.assertTrue(h["bestanden"])
        self.assertAlmostEqual(h["sharpe"], v.sharpe(r), places=3)
        self.assertEqual((h["start"], h["tage"], h["noetig"]), (str(start.date()), len(r), 0.3))
        e = self.gespeichert()
        self.assertTrue(e["freigegeben"])
        self.assertIn("Holdout bestanden", e["urteil"])
        self.assertEqual(e["holdout"], h)
        blicke = v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()
        self.assertEqual([b["strategie"] for b in blicke], [self.NAME])
        self.assertTrue((self.d / "holdout_bericht.txt").exists())

    def test_zu_wenig_vom_sharpe_heisst_durchgefallen_und_gesperrt(self):
        self.freigabe(sharpe_test=1.4)                           # noetig 0,70 - der Holdout bringt nur etwa 0,50
        h = rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        self.assertGreater(h["sharpe"], 0)
        self.assertFalse(h["bestanden"])
        e = self.gespeichert()
        self.assertFalse(e["freigegeben"])
        self.assertIn("Holdout NICHT bestanden", e["urteil"])
        self.assertNotIn("FREIGEGEBEN", e["urteil"])

    def test_uebungsregel_erfaehrt_dass_sie_nach_dem_durchfallen_weiter_uebt(self):
        """Fund der dritten Gegenpruefung: Fuer die Uebungsregel stand an der Tuer "bleibt gesperrt", obwohl
        sie nach einem Durchfallen weiter mit Spielgeld handelt (regeln.UEBUNGSREGELN)."""
        self.freigabe(sharpe_test=1.4)                           # noetig 0,70: Die Regel faellt durch
        vorher = []                                              # was VOR der Bestaetigung an der Tuer steht

        def tippen(frage):
            vorher.extend(rp.bericht)
            return "OEFFNEN"
        with mock.patch.object(rg, "UEBUNGSREGELN", {self.NAME}):
            h = rp.holdout_oeffnen(self.NAME, eingabe=tippen)
            danach = "\n".join(rp.bericht[len(vorher):])
            self.assertFalse(h["bestanden"])
            self.assertIn("Uebungsregel: Faellt sie durch", "\n".join(vorher))
            self.assertIn("handelt deshalb weiter", "\n".join(vorher))
            self.assertIn("als Uebung, nicht als gepruefte Regel", danach)
            self.assertNotIn("bleibt gesperrt. Im Schattenbetrieb", danach)
            self.assertFalse(self.gespeichert()["freigegeben"])              # die Freigabe ist trotzdem weg
            # und die Regel-Zentrale sieht es genauso: keine gepruefte Regel mehr, nur noch Uebung
            stimme = rg.stimmen_heute(rg.sammeln()[0], rg.freigabe_laden(self.d / "f.json"),
                                      heute=self.kurse["GLD"].index[-1])[0]
            self.assertEqual((stimme["geprueft"], stimme["uebung"], stimme["freigegeben"]), (False, True, True))

    def test_gewoehnliche_regel_bekommt_keinen_uebungs_hinweis(self):
        self.freigabe(sharpe_test=1.4)
        self.assertNotIn(self.NAME, rg.UEBUNGSREGELN)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")["bestanden"])
        text = "\n".join(rp.bericht)
        self.assertNotIn("Uebungsregel", text)
        self.assertIn("verliert ihre Freigabe und bleibt gesperrt", text)

    def test_negativer_sharpe_faellt_immer_durch(self):
        self.regeln_setzen(seed=7)                               # hier ist der Sharpe im Holdout leicht negativ
        self.assertLess(v.sharpe(self.erwartet()[1]), 0)
        self.freigabe(sharpe_test=-0.5)                          # die Haelfte davon waere negativ: zaehlt nicht
        h = rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        self.assertEqual(h["noetig"], 0.0)
        self.assertFalse(h["bestanden"])

    def test_nur_einmal(self):
        self.freigabe(sharpe_test=0.6)
        self.assertIsNotNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))
        self.assertEqual(len(v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()), 1)
        # Auch wenn jemand den Tresor loescht: Die Freigabe-Liste weiss es noch
        (self.d / rp.TRESOR).unlink()
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))
        self.assertFalse((self.d / rp.TRESOR).exists())

    def nicht_ersetzbar(self, dateiname, wie_oft=1):
        """Ersatz fuer validierung.schreibe_sicher: Diese eine Datei laesst sich (wie_oft-mal) nicht ersetzen,
        so wie unter Windows, wenn ein anderes Programm sie gerade festhaelt."""
        echt, rest = v.schreibe_sicher, [wie_oft]

        def schreiben(pfad, text):
            if Path(pfad).name == dateiname and rest[0] > 0:
                rest[0] -= 1
                raise PermissionError(f"{dateiname} laesst sich nicht ersetzen")
            return echt(pfad, text)
        return mock.patch.object(v, "schreibe_sicher", schreiben)

    def test_abbruch_vor_dem_speichern_der_liste_laesst_keine_durchgefallene_regel_handeln(self):
        """Fund der zweiten Gegenpruefung: Erst wurde der Tresor geschrieben, dann die Freigabe-Liste. Scheiterte
        der zweite Schritt, blieb eine durchgefallene Regel freigegeben, der Abendlauf handelte sie weiter,
        und ein zweiter Aufruf sagte nur 'schon geoeffnet' und reparierte nichts."""
        self.freigabe(sharpe_test=1.4)                           # der Holdout bringt nur etwa 0,50: faellt durch
        with self.nicht_ersetzbar("f.json"), self.assertRaises(PermissionError):
            rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        self.assertFalse(rg.holdout_blicke(self.d / rp.TRESOR)[self.NAME]["bestanden"])     # der Tresor weiss es
        self.assertTrue(self.gespeichert()["freigegeben"])       # die Liste noch nicht
        self.assertNotIn("ERGEBNIS", "\n".join(rp.bericht))      # und niemand hat das Ergebnis gesehen
        # Der Abendlauf schaut auch in den Tresor: Die Regel gilt dort nicht mehr als freigegeben
        liste, gesperrt = rg.holdout_sperren(rg.freigabe_laden(self.d / "f.json"), self.d / rp.TRESOR)
        self.assertEqual(gesperrt, [self.NAME])
        self.assertFalse(liste["regeln"][self.NAME]["freigegeben"])
        self.assertEqual(rg.erwartete_regeln(liste).get("XAUUSD", []), [])
        # Der zweite Aufruf rechnet nichts und fragt nichts, traegt das Ergebnis aber nach und zeigt es
        with mock.patch.object(v, "simuliere", side_effect=AssertionError("darf nicht neu rechnen")):
            h = rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: self.fail("darf nicht noch einmal fragen"))
        self.assertFalse(h["bestanden"])
        e = self.gespeichert()
        self.assertFalse(e["freigegeben"])
        self.assertIn("Holdout NICHT bestanden", e["urteil"])
        self.assertEqual(e["holdout"], h)
        text = "\n".join(rp.bericht)
        self.assertIn("nachgetragen", text)
        self.assertIn("NICHT BESTANDEN", text)
        self.assertEqual(len(v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()), 1)
        # Danach ist er wie immer zu
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))

    def nur_im_holdout(self, fehler):
        """Ersatz fuer validierung.simuliere: rechnet auf den Entwicklungsdaten normal und wirft 'fehler',
        sobald die Kurse in den Holdout reichen. Die Tuer rechnet vor der Bestaetigung nur die Spur der Regel
        auf den Entwicklungsdaten (fuer den Vergleich mit frueheren Blicken), den Holdout selbst erst nach
        dem Eintrag im Tresor."""
        echt = v.simuliere
        _, start = v.teile_holdout(self.kurse, rp.HOLDOUT_ANTEIL)

        def simuliere(daten, *args, **kwargs):
            if next(iter(daten.values())).index[-1] >= start:
                raise fehler
            return echt(daten, *args, **kwargs)
        return mock.patch.object(v, "simuliere", simuliere)

    def test_abbruch_beim_rechnen_wird_beim_naechsten_mal_zu_ende_gebracht(self):
        """Der Blick steht im Tresor, BEVOR im Holdout gerechnet wird. Bricht das Rechnen ab, gibt es kein
        Ergebnis und niemand hat eines gesehen. Der naechste Aufruf rechnet zu Ende, und es bleibt bei EINEM
        Eintrag."""
        self.freigabe(sharpe_test=0.6)
        with self.nur_im_holdout(KeyboardInterrupt()), self.assertRaises(KeyboardInterrupt):
            rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        tresor = self.d / rp.TRESOR
        self.assertEqual(list(rg.holdout_begonnen(tresor)), [self.NAME])
        self.assertEqual(rg.holdout_blicke(tresor), {})          # kein Ergebnis, also auch keine Sperre
        self.assertEqual(rg.holdout_sperren(rg.freigabe_laden(self.d / "f.json"), tresor)[1], [])
        self.assertNotIn("holdout", self.gespeichert())
        h = rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        self.assertTrue(h["bestanden"])
        self.assertIn("begonnen, aber nicht zu Ende gebracht", "\n".join(rp.bericht))
        blicke = v.HoldoutTresor(tresor).bisherige_blicke()
        self.assertEqual(len(blicke), 1)
        self.assertEqual(blicke[0]["ergebnis"]["sharpe"], h["sharpe"])
        self.assertEqual(rg.holdout_begonnen(tresor), {})
        self.assertEqual(self.gespeichert()["holdout"], h)

    def test_laesst_sich_der_tresor_nicht_schreiben_wird_gar_nicht_erst_gerechnet(self):
        """Sonst gaebe es ein Ergebnis ohne dauerhaften Eintrag, und die Tuer ginge spaeter noch einmal auf."""
        self.freigabe(sharpe_test=0.6)
        with self.nicht_ersetzbar(rp.TRESOR), self.nur_im_holdout(AssertionError("darf nicht rechnen")):
            self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))
        self.assertFalse((self.d / rp.TRESOR).exists())
        self.assertNotIn("holdout", self.gespeichert())
        self.assertIn("Der Holdout bleibt ZU", "\n".join(rp.bericht))

    def test_gesamt_lauf_schreibt_erst_die_liste_und_dann_den_bericht(self):
        """Fund der zweiten Gegenpruefung: Der Bericht wurde zuerst geschrieben. Liess sich die Liste dann nicht
        ersetzen, sagte der Bericht 'Freigegeben: KEINE', waehrend die alte Liste mit der alten Freigabe
        liegen blieb und abends weiter galt."""
        self.freigabe(sharpe_test=0.6)
        (self.d / "regeln_bericht.txt").write_text("alter Bericht", encoding="utf-8")
        with self.nicht_ersetzbar("f.json"), self.assertRaises(SystemExit) as abbruch:
            rp.main(["--zufall", "10"])
        self.assertIn("Die alte Freigabe-Liste gilt weiter", str(abbruch.exception))
        self.assertTrue(self.gespeichert()["freigegeben"])       # die alte Liste, unveraendert
        self.assertEqual((self.d / "regeln_bericht.txt").read_text(encoding="utf-8"), "alter Bericht")
        # Umgekehrt: Laesst sich nur der Bericht nicht schreiben, ist die Liste trotzdem neu
        echt = Path.write_text

        def nur_der_bericht_ist_offen(pfad, *args, **kwargs):
            if pfad.name.startswith("regeln_bericht"):
                raise PermissionError("Datei offen")
            return echt(pfad, *args, **kwargs)
        with mock.patch.object(Path, "write_text", nur_der_bericht_ist_offen):
            inhalt = rp.main(["--zufall", "10"])
        self.assertEqual(self.gespeichert()["punkte"], inhalt["regeln"][self.NAME]["punkte"])
        self.assertEqual(json.loads((self.d / "f.json").read_text(encoding="utf-8"))["geprueft_am"],
                         inhalt["geprueft_am"])

    def test_ohne_freigabe_bleibt_er_zu_und_es_wird_nichts_geladen(self):
        self.freigabe(sharpe_test=0.6, frei=False)
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))
        self.assertIsNone(rp.holdout_oeffnen("Gibt es nicht", eingabe=lambda frage: "OEFFNEN"))
        self.assertEqual(self.geladen, [])
        self.assertFalse((self.d / rp.TRESOR).exists())
        (self.d / "f.json").unlink()                             # ganz ohne Freigabe-Liste
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))

    def test_ohne_bestaetigung_bleibt_er_zu(self):
        self.freigabe(sharpe_test=0.6)
        vorher = (self.d / "f.json").read_text(encoding="utf-8")

        def keine_tastatur(frage):
            raise EOFError
        for eingabe in (lambda frage: "ja", lambda frage: "", keine_tastatur):
            self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=eingabe))
        self.assertFalse((self.d / rp.TRESOR).exists())
        self.assertEqual((self.d / "f.json").read_text(encoding="utf-8"), vorher)

    def test_alte_zusatzdaten_lassen_den_holdout_zu(self):
        """Sonst rechnete die Regel im letzten Teil des Holdout mit eingefrorenen Zusatzdaten, und der
        eine Blick waere fuer eine Regel verbraucht, die es so gar nicht gibt."""
        self.freigabe(sharpe_test=0.6)
        regel = rg.sammeln()[0][0]
        regel.staende = [rg.DatenStand("Makro-Zahlen von FRED", pd.Timestamp.today() - pd.Timedelta(days=40), 5,
                                       "python makro_starten.py --neu-laden")]

        def darf_nicht_fragen(frage):
            self.fail("Die Bestaetigung darf gar nicht erst kommen")
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=darf_nicht_fragen))
        self.assertFalse((self.d / rp.TRESOR).exists())
        regel.staende = [rg.DatenStand("Makro-Zahlen von FRED", pd.Timestamp.today(), 5)]
        self.assertIsNotNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))   # frisch: geht auf

    def test_zu_kurzer_holdout_bleibt_zu(self):
        self.regeln_setzen(seed=4, tage=1000)                    # 20 % davon sind nur 200 Handelstage
        self.freigabe(sharpe_test=0.6)
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))
        self.assertFalse((self.d / rp.TRESOR).exists())

    def test_beginnt_nie_vor_der_grenze_aus_der_pruefung(self):
        start, r = self.erwartet()
        spaeter = r.index[100]                                   # die Pruefung hat (angeblich) bis hierhin gesehen
        self.freigabe(sharpe_test=0.02, holdout_start=str(spaeter.date()))
        h = rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        self.assertEqual((h["start"], h["tage"]), (str(spaeter.date()), len(r) - 100))

    def test_kuenstliche_freigabe_oeffnet_keinen_echten_holdout(self):
        self.freigabe(sharpe_test=0.6)
        inhalt = json.loads((self.d / "f.json").read_text(encoding="utf-8"))
        (self.d / "f.json").write_text(json.dumps({**inhalt, "kuenstlich": True}), encoding="utf-8")
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN"))

    def test_gesamt_lauf_laesst_durchgefallene_gesperrt(self):
        self.freigabe(sharpe_test=1.4)
        rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")       # faellt durch
        alt_min = rp.MIN_PUNKTE
        rp.MIN_PUNKTE = 0                            # so wuerden die fuenf Pruefungen JEDE Regel freigeben
        try:
            inhalt = rp.main(["--zufall", "10"])
        finally:
            rp.MIN_PUNKTE = alt_min
        e = inhalt["regeln"][self.NAME]
        self.assertFalse(e["freigegeben"])
        self.assertIn("Holdout NICHT bestanden", e["urteil"])
        self.assertFalse(e["holdout"]["bestanden"])
        self.assertIn("holdout_start", e)
        # Dasselbe, wenn der Tresor fehlt: Dann traegt die alte Freigabe-Liste die Sperre weiter
        (self.d / rp.TRESOR).unlink()
        rp.MIN_PUNKTE = 0
        try:
            inhalt = rp.main(["--zufall", "10"])
        finally:
            rp.MIN_PUNKTE = alt_min
        self.assertFalse(inhalt["regeln"][self.NAME]["freigegeben"])

    def andere_regel(self, name, strategie=v.sma_strategie, params=None, kurse=None, ziel="GLD", gitter=None,
                     sharpe_test=0.6):
        """Eine Regel mit anderem Namen laden lassen und als freigegeben eintragen. Ohne weitere Angaben:
        dieselben Kurse, derselbe Markt, genau eine Variante. Rueckgabe: die Regel."""
        params = params or {"sma": 200}
        kurse = kurse if kurse is not None else self.kurse
        regel = rg.Regel(name, "Grundregel", ziel, strategie, gitter or [params], params, kurse)
        rg.sammeln = lambda demo=False, nur=None: ([regel], [])
        inhalt = json.loads((self.d / "f.json").read_text(encoding="utf-8"))
        inhalt["regeln"][name] = {"bereich": "Grundregel", "ziel": ziel, "mt5": "XAUUSD", "freigegeben": True,
                                  "punkte": 5, "urteil": "5/5 -> FREIGEGEBEN fuer Paper Trading", "params": params,
                                  "werte": {"sharpe_oos": sharpe_test}}
        (self.d / "f.json").write_text(json.dumps(inhalt), encoding="utf-8")
        return regel

    def test_dieselbe_regel_unter_anderem_namen_bekommt_keinen_zweiten_blick(self):
        """Fund der zweiten Gegenpruefung: Die Sperre 'nur einmal' hing nur am Namen. Dieselbe Funktion mit
        denselben Parametern und Kursen bekam als 'SMA 200 (Gold)' einen zweiten Blick."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])
        blick = v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()[0]
        self.assertEqual(list(blick["spuren"]), ['{"sma": 200}'])    # je Variante der Regel eine Spur
        spur = blick["spuren"]['{"sma": 200}']
        self.assertEqual(spur["ab"], "2005-01-07")               # der Tresor merkt sich, was die Regel tut
        self.assertGreater(len(spur["wochen"].split(",")), 400)
        self.assertEqual(blick["maerkte"], ["GLD"])
        self.assertNotIn("spuren", self.gespeichert()["holdout"])    # ... die Freigabe-Liste bleibt schlank

        self.andere_regel("SMA 200 (Gold)")
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold)", **oeffnen))
        text = " ".join(rp.bericht)
        self.assertIn('fuer die Regel "SMA 200 (GLD)" geoeffnet (nicht bestanden)', text)
        self.assertIn("Gleichlauf der Wochenrenditen 1.00", text)
        # Auch eine kaum veraenderte Einstellung ist dieselbe Wette
        self.andere_regel("SMA 190 (GLD)", params={"sma": 190})
        self.assertIsNone(rp.holdout_oeffnen("SMA 190 (GLD)", **oeffnen))
        self.assertEqual(len(v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()), 1)

        # Eine wirklich andere Regel auf demselben Markt bekommt ihren eigenen Blick
        def gegenteil(daten, params):                # investiert, wenn der Kurs UNTER dem Durchschnitt liegt
            return 1.0 - v.sma_strategie(daten, params)
        self.andere_regel("Gegenteil (GLD)", strategie=gegenteil)
        self.assertIsNotNone(rp.holdout_oeffnen("Gegenteil (GLD)", **oeffnen))
        self.assertEqual([b["strategie"] for b in v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()],
                         [self.NAME, "Gegenteil (GLD)"])

    def test_gesamt_lauf_sperrt_dieselbe_regel_auch_unter_anderem_namen(self):
        self.freigabe(sharpe_test=1.4)
        rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")       # faellt durch
        regel = rg.Regel("SMA 200 (Gold)", "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200},
                         self.kurse)
        rg.sammeln = lambda demo=False, nur=None: ([regel], [])
        alt_min = rp.MIN_PUNKTE
        rp.MIN_PUNKTE = 0                            # so wuerden die fuenf Pruefungen JEDE Regel freigeben
        try:
            e = rp.main(["--zufall", "10"])["regeln"]["SMA 200 (Gold)"]
            self.assertFalse(e["freigegeben"])
            self.assertIn('Holdout NICHT bestanden (als "SMA 200 (GLD)"): gesperrt', e["urteil"])
            self.assertEqual((e["holdout"]["wie"], e["holdout"]["gleichlauf"]), (self.NAME, 1.0))
            self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold)", eingabe=lambda frage: "OEFFNEN"))
            self.assertIn('fuer die fast gleiche Regel "SMA 200 (GLD)" schon', " ".join(rp.bericht))
            # Fehlt der Tresor, traegt die Freigabe-Liste die geerbte Sperre weiter
            (self.d / rp.TRESOR).unlink()
            e = rp.main(["--zufall", "10"])["regeln"]["SMA 200 (Gold)"]
            self.assertFalse(e["freigegeben"])
            self.assertEqual(e["holdout"]["wie"], self.NAME)
        finally:
            rp.MIN_PUNKTE = alt_min

    def test_blicke_ohne_spur_aus_der_zeit_davor_zaehlen_nur_ueber_den_namen(self):
        self.freigabe(sharpe_test=1.4)
        rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        tresor = self.d / rp.TRESOR
        eintraege = json.loads(tresor.read_text(encoding="utf-8"))
        spuren = eintraege[0].pop("spuren")          # so sah ein Eintrag vor dem 20.11.2026 aus
        eintraege[0].pop("maerkte")
        tresor.write_text(json.dumps(eintraege), encoding="utf-8")
        self.assertIsNone(rg.aehnlicher_blick(tresor, "SMA 200 (Gold)", spuren, rp.HOLDOUT_GLEICHLAUF))
        self.assertIsNone(rg.aehnlicher_blick(tresor, "SMA 200 (Gold)", None, rp.HOLDOUT_GLEICHLAUF))
        self.assertIn(self.NAME, rp.holdout_blicke(tresor))      # die Sperre ueber den Namen gilt weiter
        # Ob eine andere Regel dieselbe Wette ist, laesst sich bei so einem Eintrag nicht sagen: Die Tuer bleibt zu
        self.andere_regel("SMA 200 (Gold)")
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold)", eingabe=lambda frage: "OEFFNEN"))
        self.assertIn("laesst sich nicht pruefen", " ".join(rp.bericht))
        # Ein Eintrag aus den ersten Stunden des 20.11.2026 hat genau EINE Spur: Die zaehlt weiter
        eintraege[0]["spur"] = spuren['{"sma": 200}']
        tresor.write_text(json.dumps(eintraege), encoding="utf-8")
        doppelt = rg.aehnlicher_blick(tresor, "SMA 200 (Gold)", spuren, rp.HOLDOUT_GLEICHLAUF)
        self.assertEqual((doppelt[0]["strategie"], round(doppelt[1], 6)), (self.NAME, 1.0))

    def drei_varianten(self):
        """Die Regel so laden lassen, wie die Regel-Zentrale sie wirklich baut: mit drei Varianten im Gitter."""
        gitter = v.parameter_gitter(sma=[150, 200, 250])
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, gitter, {"sma": 200}, self.kurse)
        rg.sammeln = lambda demo=False, nur=None: ([regel], [])
        return regel

    def gleichlauf_vorher(self, kurse_a, params_a, kurse_b, params_b):
        """So verglich die Tuer bis zur dritten Gegenpruefung: EINE Spur je Regel, nach Kosten, mit Anlauf."""
        def spur(kurse, params):
            entw, _ = v.teile_holdout(kurse, rp.HOLDOUT_ANTEIL)
            r = v.simuliere(entw, v.sma_strategie(entw, params), rp.KOSTEN).renditen
            return (1 + r).resample("W-FRI").prod() - 1
        a, b = spur(kurse_a, params_a), spur(kurse_b, params_b)
        gemeinsam = a.index.intersection(b.index)
        return float(a.loc[gemeinsam].corr(b.loc[gemeinsam]))

    def test_andere_variante_derselben_regel_bekommt_keinen_zweiten_blick(self):
        """Fund der dritten Gegenpruefung: Der Tresor merkte sich nur die Spur der Variante, die gerade
        gewaehlt war. Waehlte der Walk-Forward spaeter eine andere (nach einem Jahr neuer Daten kommt das oft
        vor), bekam dieselbe Regel unter einem neuen Namen einen zweiten Blick: SMA 150 und SMA 200 laufen
        nicht gleich genug. Unter dem alten Namen waere sie gesperrt geblieben."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.drei_varianten()
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])
        blick = v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()[0]
        self.assertEqual(sorted(blick["spuren"]), ['{"sma": 150}', '{"sma": 200}', '{"sma": 250}'])
        # Vorbedingung: Nach der alten Rechnung waere die Variante 150 eine andere Wette gewesen
        self.assertLess(self.gleichlauf_vorher(self.kurse, {"sma": 200}, self.kurse, {"sma": 150}),
                        rp.HOLDOUT_GLEICHLAUF)
        kopie = "SMA 200 (Gold, Variante 150)"       # der Name passt zur Hypothese "SMA 200", gehandelt wird 150
        self.andere_regel(kopie, params={"sma": 150})
        self.assertIsNone(rp.holdout_oeffnen(kopie, **oeffnen))
        text = " ".join(rp.bericht)
        self.assertIn('fuer die Regel "SMA 200 (GLD)" geoeffnet (nicht bestanden)', text)
        self.assertIn("fast genauso wie eine Variante von damals", text)
        self.assertEqual(len(v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()), 1)
        # Der Gesamt-Lauf vererbt die Sperre genauso: Sonst duerfte die umbenannte Regel weiter handeln
        alt_min, rp.MIN_PUNKTE = rp.MIN_PUNKTE, 0
        try:
            e = rp.main(["--zufall", "10"])["regeln"][kopie]
        finally:
            rp.MIN_PUNKTE = alt_min
        self.assertFalse(e["freigegeben"])
        self.assertIn('Holdout NICHT bestanden (als "SMA 200 (GLD)"): gesperrt', e["urteil"])
        self.assertEqual((e["holdout"]["wie"], e["holdout"]["gleichlauf"]), (self.NAME, 1.0))

    def test_kleiner_einsatz_ist_dieselbe_wette(self):
        """Fund der dritten Gegenpruefung: Dieselbe Regel mit einem Zweihundertstel des Einsatzes bekam einen
        zweiten Blick. Die Spur stand in ganzen Basispunkten nach Kosten, und bei so kleinem Einsatz blieben
        fast nur die festen Gebuehren uebrig."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])

        def winzig(daten, params):
            return v.sma_strategie(daten, params) * 0.005
        self.andere_regel("SMA 200 winzig (GLD)", strategie=winzig)
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 winzig (GLD)", **oeffnen))
        self.assertIn("Gleichlauf der Wochenrenditen 1.00", " ".join(rp.bericht))

    def test_spaeter_beginnende_kurse_oeffnen_keinen_zweiten_blick(self):
        """Fund der dritten Gegenpruefung: Dieselbe Regel mit denselben Parametern bekam einen zweiten Blick,
        wenn ihre Kurse nur spaeter anfingen. Die 200 Tage Anlauf (noch kein Durchschnitt, also kein Handel)
        zaehlten in der Spur mit und drueckten den Gleichlauf unter die Grenze. Fingen die Kurse so spaet an,
        dass es keine zwei gemeinsamen Jahre mehr gab, ging die Tuer ohne Vergleich auf."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])
        tresor = self.d / rp.TRESOR

        # 1000 Handelstage spaeter: Es bleiben genug gemeinsame Wochen, und ab dem ersten Handel ist es dieselbe Spur
        spaeter = {"GLD": self.kurse["GLD"].iloc[1000:]}
        self.assertLess(self.gleichlauf_vorher(self.kurse, {"sma": 200}, spaeter, {"sma": 200}),
                        rp.HOLDOUT_GLEICHLAUF)               # vorher: "andere Wette"
        self.andere_regel("SMA 200 (Gold ab 2008)", kurse=spaeter)
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold ab 2008)", **oeffnen))
        self.assertIn("Gleichlauf der Wochenrenditen 1.00", " ".join(rp.bericht))

        # 1700 Handelstage spaeter: zu wenige gemeinsame Wochen fuer einen Vergleich. Derselbe Markt, und der
        # Holdout ueberschneidet sich mit dem von damals: Im Zweifel bleibt er zu.
        sehr_spaet = {"GLD": self.kurse["GLD"].iloc[1700:]}
        regel = self.andere_regel("SMA 200 (Gold ab 2011)", kurse=sehr_spaet)
        entw, start = v.teile_holdout(sehr_spaet, rp.HOLDOUT_ANTEIL)
        self.assertGreaterEqual(int((sehr_spaet["GLD"].index >= start).sum()), rp.HOLDOUT_MIN_TAGE)
        spuren = rp.spuren_der_varianten(regel, entw, {"sma": 200})
        self.assertIsNone(rg.aehnlicher_blick(tresor, regel.name, spuren, rp.HOLDOUT_GLEICHLAUF))
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold ab 2011)", **oeffnen))
        text = " ".join(rp.bericht)
        self.assertIn("laesst sich nicht pruefen", text)
        self.assertIn("Im Zweifel bleibt er zu", text)
        self.assertEqual(len(v.HoldoutTresor(tresor).bisherige_blicke()), 1)

        # Dieselben spaeten Kurse als ANDERER Markt: Da gibt es keinen frueheren Blick, der zaehlen koennte
        silber = {"SLV": sehr_spaet["GLD"]}
        self.andere_regel("SMA 200 (Silber)", kurse=silber, ziel="SLV")
        self.assertIsNotNone(rp.holdout_oeffnen("SMA 200 (Silber)", **oeffnen))
        self.assertEqual(v.HoldoutTresor(tresor).bisherige_blicke()[-1]["maerkte"], ["SLV"])

    def test_spaetere_kurse_und_andere_variante_oeffnen_keinen_zweiten_blick(self):
        """Fund der kleinen Gegenpruefung (20.11.2026): Dieselbe Regel mit ihren drei Varianten bekam unter
        einem neuen Namen einen zweiten Blick, wenn ihre Kurse 1650 Tage spaeter anfingen und der Walk-Forward
        die schnelle Variante gewaehlt hatte. Nur die schnelle war noch vergleichbar, die beiden langsamen
        zaehlten als 'haben keinen Partner', und damit galt es nicht mehr als dieselbe Familie."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.drei_varianten()
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])
        tresor = self.d / rp.TRESOR
        blick = v.HoldoutTresor(tresor).bisherige_blicke()[0]
        self.assertEqual(blick["params"], {"sma": 200})

        gitter = v.parameter_gitter(sma=[150, 200, 250])
        spaeter = {"GLD": self.kurse["GLD"].iloc[1650:]}
        kopie = "SMA 200 (Gold ab 2011)"
        regel = self.andere_regel(kopie, params={"sma": 150}, kurse=spaeter, gitter=gitter)
        entw, start = v.teile_holdout(spaeter, rp.HOLDOUT_ANTEIL)
        self.assertGreaterEqual(int((spaeter["GLD"].index >= start).sum()), rp.HOLDOUT_MIN_TAGE)
        spuren = rp.spuren_der_varianten(regel, entw, {"sma": 150})
        # Vorbedingungen: Die schnelle Variante ist vergleichbar und laeuft wie die 150 von damals, aber nicht
        # wie die damals gepruefte 200. Die beiden langsamen lassen sich mit nichts vergleichen
        self.assertGreaterEqual(v.gleichlauf(spuren['{"sma": 150}'], blick["spuren"]['{"sma": 150}']),
                                rp.HOLDOUT_GLEICHLAUF)
        self.assertLess(v.gleichlauf(spuren['{"sma": 150}'], blick["spuren"]['{"sma": 200}']), rp.HOLDOUT_GLEICHLAUF)
        for langsam in ('{"sma": 200}', '{"sma": 250}'):
            for damals in blick["spuren"].values():
                self.assertIsNone(v.gleichlauf(spuren[langsam], damals))
        for gewaehlt in (150, 200, 250):
            self.assertEqual(rg.wette_vergleichen(spuren, {"sma": gewaehlt}, blick, rp.HOLDOUT_GLEICHLAUF)[0], "unklar")

        self.assertIsNone(rp.holdout_oeffnen(kopie, **oeffnen))
        text = " ".join(rp.bericht)
        self.assertIn('fuer die Regel "SMA 200 (GLD)" geoeffnet (nicht bestanden)', text)
        self.assertIn("laesst sich nicht pruefen", text)
        self.assertIn("Im Zweifel bleibt er zu", text)
        self.assertEqual(len(v.HoldoutTresor(tresor).bisherige_blicke()), 1)
        # Ein Anfang nur 50 Tage frueher, und alle drei Varianten sind vergleichbar: dieselbe Wette, mit Zahl
        etwas_frueher = {"GLD": self.kurse["GLD"].iloc[1600:]}
        self.andere_regel("SMA 200 (Gold ab 2010)", params={"sma": 150}, kurse=etwas_frueher, gitter=gitter)
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold ab 2010)", **oeffnen))
        self.assertIn("fast genauso wie eine Variante von damals", " ".join(rp.bericht))

    def test_bestandener_blick_verdeckt_die_sperre_eines_durchgefallenen_nicht(self):
        """Fund der kleinen Gegenpruefung (20.11.2026): Lief eine Regel wie ZWEI fruehere Blicke, zaehlte im
        Gesamt-Lauf nur der aehnlichste. Hatte der bestanden, erbte die Regel die Sperre des durchgefallenen
        nicht und durfte handeln, obwohl dieselbe Wette im Holdout schon einmal durchgefallen war."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.freigabe(sharpe_test=1.4)
        tresor = self.d / rp.TRESOR
        self.andere_regel("SMA 180 (GLD)", params={"sma": 180}, sharpe_test=5.0)     # verlangt viel: faellt durch
        self.assertFalse(rp.holdout_oeffnen("SMA 180 (GLD)", **oeffnen)["bestanden"])
        self.andere_regel("SMA 220 (GLD)", params={"sma": 220}, sharpe_test=0.01)    # verlangt wenig: besteht
        self.assertTrue(rp.holdout_oeffnen("SMA 220 (GLD)", **oeffnen)["bestanden"])
        # Die Regel SMA 200 laeuft wie beide, und der BESTANDENE Blick ist der aehnlichere
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200}, self.kurse)
        entw, _ = v.teile_holdout(self.kurse, rp.HOLDOUT_ANTEIL)
        spuren = rp.spuren_der_varianten(regel, entw, {"sma": 200})
        je = {b["strategie"]: rg.wette_vergleichen(spuren, {"sma": 200}, b, rp.HOLDOUT_GLEICHLAUF)
              for b in v.HoldoutTresor(tresor).bisherige_blicke()}
        self.assertEqual({n: u for n, (u, _) in je.items()}, {"SMA 180 (GLD)": "gleich", "SMA 220 (GLD)": "gleich"})
        self.assertGreater(je["SMA 220 (GLD)"][1], je["SMA 180 (GLD)"][1])
        aehnlichster = rg.aehnlicher_blick(tresor, self.NAME, spuren, rp.HOLDOUT_GLEICHLAUF, {"sma": 200})
        self.assertEqual(aehnlichster[0]["strategie"], "SMA 220 (GLD)")
        gesperrt = rg.aehnlicher_blick(tresor, self.NAME, spuren, rp.HOLDOUT_GLEICHLAUF, {"sma": 200},
                                       durchgefallen=True)
        self.assertEqual(gesperrt[0]["strategie"], "SMA 180 (GLD)")
        # Der Gesamt-Lauf sperrt sie als die durchgefallene
        e = self.gesamt_lauf(regel)
        self.assertFalse(e["freigegeben"])
        self.assertIn('Holdout NICHT bestanden (als "SMA 180 (GLD)"): gesperrt', e["urteil"])
        self.assertEqual((e["holdout"]["wie"], e["holdout"]["bestanden"]), ("SMA 180 (GLD)", False))
        # Gibt es nur den bestandenen Blick, erbt sie nichts
        blicke = [b for b in v.HoldoutTresor(tresor).bisherige_blicke() if b["strategie"] == "SMA 220 (GLD)"]
        tresor.write_text(json.dumps(blicke), encoding="utf-8")
        self.assertIsNone(rg.aehnlicher_blick(tresor, self.NAME, spuren, rp.HOLDOUT_GLEICHLAUF, {"sma": 200},
                                              durchgefallen=True))

    def test_unlesbarer_tresor_faellt_vor_dem_rechnen_auf(self):
        """Fund der kleinen Gegenpruefung (20.11.2026): Eine leere oder halbe Tresor-Datei fiel im Gesamt-Lauf
        erst ganz am Ende auf, mit einer Python-Fehlermeldung, und weder Liste noch Bericht wurden geschrieben.
        An der Tuer gab es dieselbe Fehlermeldung statt eines Satzes."""
        self.freigabe(sharpe_test=1.4)
        tresor, liste = self.d / rp.TRESOR, (self.d / "f.json")
        vorher = liste.read_text(encoding="utf-8")
        for inhalt, grund in (("", "JSONDecodeError"), ('[{"zeit": "2026-11-20 12:00", "strat', "JSONDecodeError"),
                              ("{}", "falscher Aufbau"), ("null", "falscher Aufbau"), ("[1, 2]", "falscher Aufbau"),
                              (json.dumps([{"ergebnis": "kein Verzeichnis"}]), "AttributeError"),
                              (json.dumps([{"ergebnis": {"tuer": rg.TUER}}]), "KeyError")):
            tresor.write_text(inhalt, encoding="utf-8")
            self.geladen.clear()
            with self.assertRaises(SystemExit) as abbruch:
                rp.main(["--zufall", "10"])
            text = str(abbruch.exception)
            self.assertIn("Abbruch, es wurde nichts geprueft und nichts gespeichert", text)
            self.assertIn(f"{rp.TRESOR} laesst sich nicht lesen ({grund})", text)
            self.assertIn("umbenennen (nicht loeschen)", text)
            self.assertEqual(self.geladen, [])                   # es wurde gar nicht erst geladen und gerechnet
            self.assertEqual(liste.read_text(encoding="utf-8"), vorher)
            self.assertEqual(tresor.read_text(encoding="utf-8"), inhalt)     # die Datei bleibt, wie sie ist
            gefragt = []
            self.assertIsNone(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: gefragt.append(frage) or "OEFFNEN"))
            text = " ".join(rp.bericht)
            self.assertIn("Der Holdout bleibt ZU", text)
            self.assertIn(f"laesst sich nicht lesen ({grund})", text)
            self.assertEqual((gefragt, self.geladen), ([], []))
        # Der Ausweg aus der Meldung stimmt: Datei umbenennen, Gesamt-Lauf starten - dann laeuft er durch
        tresor.rename(self.d / "holdout_tresor_kaputt.json")
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200}, self.kurse)
        self.assertIn("urteil", self.gesamt_lauf(regel))

    def test_nicht_vergleichbar_zaehlt_nur_bei_gleichem_markt_und_ueberlappendem_holdout(self):
        tresor = self.d / rp.TRESOR
        zufall = np.random.default_rng(1)            # Spuren, die sich wirklich bewegen (sonst kein Gleichlauf)
        spur = v.wochen_spur(pd.Series(zufall.normal(0, 0.01, 1500), index=pd.bdate_range("2005-01-03", periods=1500)))
        kurz = v.wochen_spur(pd.Series(zufall.normal(0, 0.01, 1500), index=pd.bdate_range("2010-06-01", periods=1500)))
        self.assertIsNone(v.gleichlauf(spur, kurz))              # Vorbedingung: zu wenige gemeinsame Wochen
        self.assertEqual(round(v.gleichlauf(spur, spur), 6), 1.0)
        eintrag = {"zeit": "2026-11-20 12:00", "strategie": "Alt", "params": {}, "fingerabdruck": "x",
                   "holdout_start": "2011-01-03", "maerkte": ["GLD"], "spuren": {"{}": spur},
                   "ergebnis": {"tuer": rg.TUER, "bestanden": False, "bis": "2014-12-31"}}
        tresor.write_text(json.dumps([eintrag]), encoding="utf-8")

        def frage(maerkte, holdout_start, name="Neu"):
            return rg.nicht_vergleichbarer_blick(tresor, name, {"{}": kurz}, maerkte, holdout_start, {},
                                                 rp.HOLDOUT_GLEICHLAUF)
        self.assertEqual(frage(["GLD"], "2014-06-02")["strategie"], "Alt")   # gleicher Markt, Holdouts ueberlappen
        self.assertEqual(frage(["SPY", "GLD"], "2014-06-02")["strategie"], "Alt")    # ein Korb, der GLD enthaelt
        self.assertIsNone(frage(["SPY"], "2014-06-02"))                      # anderer Markt
        self.assertIsNone(frage(["GLD"], "2015-01-02"))                      # Holdout beginnt nach dem damaligen Ende
        self.assertIsNone(frage(["GLD"], "2014-06-02", name="Alt"))          # der eigene Blick zaehlt hier nicht
        # Fehlen im alten Eintrag Maerkte oder Ende, gilt er als ueberschneidend (lieber zu)
        eintrag.pop("maerkte")
        eintrag["ergebnis"] = {"tuer": rg.TUER, "status": "begonnen"}
        tresor.write_text(json.dumps([eintrag]), encoding="utf-8")
        self.assertEqual(frage(["SPY"], "2030-01-02")["strategie"], "Alt")
        # Sind die Spuren vergleichbar, ist das hier nie ein Grund (dann entscheidet der Gleichlauf)
        self.assertIsNone(rg.nicht_vergleichbarer_blick(tresor, "Neu", {"{}": spur}, ["GLD"], "2014-06-02", {},
                                                        rp.HOLDOUT_GLEICHLAUF))

    def test_fehlt_der_tresor_bleibt_die_tuer_fuer_andere_zu_und_der_gesamt_lauf_baut_ihn_nach(self):
        """Fund der dritten Gegenpruefung: War nur die Tresor-Datei weg (zum Beispiel nach einem Umzug, bei dem
        nur die Freigabe-Liste mitkam), stand kein Wort im Bericht. Die Sperre ueber den Namen hielt, aber
        dieselbe Regel unter anderem Namen wurde freigegeben und bekam einen zweiten Blick."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])
        original = rg.sammeln()[0][0]
        tresor = self.d / rp.TRESOR
        tresor.unlink()
        liste = rg.freigabe_laden(self.d / "f.json")
        self.assertEqual(rg.blicke_ohne_tresor(liste, tresor), [self.NAME])

        kopie = self.andere_regel("SMA 200 (Gold)")
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold)", **oeffnen))
        text = " ".join(rp.bericht)
        self.assertIn('kennt eine Schlusspruefung fuer "SMA 200 (GLD)"', text)
        self.assertIn("zurueckkopieren", text)
        self.assertFalse(tresor.exists())                        # nichts gerechnet, nichts gespeichert

        alt_min, rp.MIN_PUNKTE = rp.MIN_PUNKTE, 0                # so wuerden die fuenf Pruefungen JEDE Regel freigeben
        try:
            # Gibt es die Regel nicht mehr, kann der Gesamt-Lauf nichts nachbauen: Er warnt, und die Tuer bleibt zu
            rg.sammeln = lambda demo=False, nur=None: ([kopie], [])
            inhalt = rp.main(["--zufall", "10"])
            text = "\n".join(rp.bericht)
            self.assertIn('ACHTUNG: Die Freigabe-Liste kennt eine Schlusspruefung fuer "SMA 200 (GLD)"', text)
            self.assertIn("bleibt der Holdout fuer alle anderen Regeln zu", text)
            self.assertIn("holdout", inhalt["regeln"][self.NAME])    # die Liste traegt den Blick weiter
            self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold)", **oeffnen))
            self.assertFalse(tresor.exists())
            # Gibt es die Regel noch, baut der Gesamt-Lauf ihren Eintrag nach - und erkennt damit die Kopie
            rg.sammeln = lambda demo=False, nur=None: ([original, kopie], [])
            inhalt = rp.main(["--zufall", "10"])
        finally:
            rp.MIN_PUNKTE = alt_min
        text = "\n".join(rp.bericht)
        self.assertIn("Der Eintrag wurde nachgebaut", text)
        self.assertNotIn("ACHTUNG: Die Freigabe-Liste kennt eine Schlusspruefung", text)
        blicke = v.HoldoutTresor(tresor).bisherige_blicke()
        self.assertEqual([(b["strategie"], b["ergebnis"]["bestanden"], "nachgebaut" in b) for b in blicke],
                         [(self.NAME, False, True)])
        # Die Liste wusste noch, welche Variante damals im Holdout stand: Der Nachbau weiss es damit auch
        self.assertEqual(blicke[0]["params"], {"sma": 200})
        self.assertNotIn("variante_unsicher", blicke[0])
        self.assertEqual(sorted(blicke[0]["spuren"]), ['{"sma": 200}'])
        self.assertEqual(rg.blicke_ohne_tresor(inhalt, tresor), [])
        e = inhalt["regeln"]["SMA 200 (Gold)"]
        self.assertFalse(e["freigegeben"])
        self.assertIn('Holdout NICHT bestanden (als "SMA 200 (GLD)"): gesperrt', e["urteil"])
        self.assertFalse(inhalt["regeln"][self.NAME]["freigegeben"])
        self.assertIsNone(rp.holdout_oeffnen("SMA 200 (Gold)", **oeffnen))
        # Ein Teil-Lauf schreibt nichts in den Tresor
        tresor.unlink()
        rp.main(["--zufall", "10", "--nur", "Grundregel"])
        self.assertFalse(tresor.exists())
        # Ein aelterer Eintrag der Liste nennt die gepruefte Variante nicht: Der Nachbau vermerkt das, und beim
        # Vergleich zaehlt dann jede Variante der Regel, als waere sie die gepruefte
        liste = rg.freigabe_laden(self.d / "f.json")
        del liste["regeln"][self.NAME]["holdout"]["params"]
        (self.d / "f.json").write_text(json.dumps(liste), encoding="utf-8")
        rp.MIN_PUNKTE = 0
        try:
            rp.main(["--zufall", "10"])
        finally:
            rp.MIN_PUNKTE = alt_min
        blick = v.HoldoutTresor(tresor).bisherige_blicke()[0]
        self.assertTrue(blick["variante_unsicher"])
        self.assertEqual(blick["params"], {"sma": 200})          # nur als Anhalt: die heute gewaehlte Variante

    def test_begonnener_blick_merkt_sich_am_ende_womit_wirklich_gerechnet_wurde(self):
        """Fund der dritten Gegenpruefung: Brach der erste Blick beim Rechnen ab und waehlte ein Gesamt-Lauf
        danach eine andere Variante, standen im Tresor am Ende die neuen Parameter neben der ALTEN Spur."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.drei_varianten()
        self.freigabe(sharpe_test=0.02)
        with self.nur_im_holdout(KeyboardInterrupt()), self.assertRaises(KeyboardInterrupt):
            rp.holdout_oeffnen(self.NAME, **oeffnen)
        tresor = self.d / rp.TRESOR
        self.assertEqual(list(rg.holdout_begonnen(tresor)), [self.NAME])
        # So sah ein begonnener Eintrag aus den ersten Stunden des 20.11.2026 aus: eine Spur, die der Variante 200
        eintraege = json.loads(tresor.read_text(encoding="utf-8"))
        eintraege[0]["spur"] = eintraege[0].pop("spuren")['{"sma": 200}']
        eintraege[0].pop("maerkte")
        tresor.write_text(json.dumps(eintraege), encoding="utf-8")
        self.freigabe(sharpe_test=0.02)
        liste = json.loads((self.d / "f.json").read_text(encoding="utf-8"))
        liste["regeln"][self.NAME]["params"] = {"sma": 150}      # der Gesamt-Lauf hat inzwischen 150 gewaehlt
        (self.d / "f.json").write_text(json.dumps(liste), encoding="utf-8")
        self.assertIsNotNone(rp.holdout_oeffnen(self.NAME, **oeffnen))
        blick = v.HoldoutTresor(tresor).bisherige_blicke()[0]
        self.assertEqual(blick["params"], {"sma": 150})
        self.assertNotIn("spur", blick)
        self.assertEqual(sorted(blick["spuren"]), ['{"sma": 150}', '{"sma": 200}', '{"sma": 250}'])
        self.assertEqual(blick["maerkte"], ["GLD"])
        entw, _ = v.teile_holdout(self.kurse, rp.HOLDOUT_ANTEIL)
        erwartet = v.wochen_spur(v.simuliere(entw, v.sma_strategie(entw, {"sma": 150}), rp.KOSTEN).brutto)
        self.assertEqual(blick["spuren"]['{"sma": 150}'], erwartet)

    def test_andere_regel_mit_einer_aehnlichen_variante_behaelt_ihren_blick(self):
        """Fund der dritten Gegenpruefung, die andere Richtung: Werden ALLE Varianten zweier Regeln verglichen,
        trifft die Sperre auch eine wirklich andere Regel, sobald EINE Einstellung in ihrem Gitter fast wie
        die geprueften Regel laeuft (zum Beispiel eine, bei der ihr zweiter Filter aus ist). Es zaehlt deshalb
        die gewaehlte Variante - es sei denn, es ist dieselbe Familie von Varianten."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.drei_varianten()
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])
        tresor = self.d / rp.TRESOR
        blick = v.HoldoutTresor(tresor).bisherige_blicke()[0]
        gitter = [{"kurz": 0}, {"kurz": 20}, {"kurz": 40}]
        # Vorbedingung: Die Variante ohne zweiten Filter IST SMA 200, die anderen laufen ganz anders
        regel = self.andere_regel("Ruecksetzer (GLD)", strategie=mit_zweitem_filter, params={"kurz": 0}, gitter=gitter)
        entw, _ = v.teile_holdout(self.kurse, rp.HOLDOUT_ANTEIL)
        spuren = rp.spuren_der_varianten(regel, entw)
        self.assertEqual(round(v.gleichlauf(spuren['{"kurz": 0}'], blick["spuren"]['{"sma": 200}']), 3), 1.0)
        self.assertLess(v.gleichlauf(spuren['{"kurz": 20}'], blick["spuren"]['{"sma": 200}']), 0.7)
        # Hat sie genau diese Variante gewaehlt, ist es dieselbe Wette wie die damals gepruefte
        self.assertIsNone(rp.holdout_oeffnen("Ruecksetzer (GLD)", **oeffnen))
        self.assertIn("ist dieselbe Wette", " ".join(rp.bericht))
        # Hat sie eine andere gewaehlt, bekommt sie ihren eigenen Blick
        self.andere_regel("Ruecksetzer (GLD)", strategie=mit_zweitem_filter, params={"kurz": 20}, gitter=gitter)
        self.assertIsNotNone(rp.holdout_oeffnen("Ruecksetzer (GLD)", **oeffnen))
        blicke = v.HoldoutTresor(tresor).bisherige_blicke()
        self.assertEqual([(b["strategie"], b["params"]) for b in blicke],
                         [(self.NAME, {"sma": 200}), ("Ruecksetzer (GLD)", {"kurz": 20})])
        self.assertEqual(self.gespeichert_als("Ruecksetzer (GLD)")["holdout"]["params"], {"kurz": 20})

    def test_blick_einer_regel_mit_aehnlicher_variante_verbraucht_nicht_den_der_grundregel(self):
        """Dieselbe Lage andersherum: Erst bekommt die Regel mit dem zweiten Filter ihren Blick (geprueft wird
        ihre Variante kurz=20). Danach will SMA 200 den ihren. Im Gitter der ersten gibt es zwar eine Variante,
        die wie SMA 200 laeuft, geprueft wurde aber eine andere."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        gitter = [{"kurz": 0}, {"kurz": 20}, {"kurz": 40}]
        self.freigabe(sharpe_test=0.6)
        self.andere_regel("Ruecksetzer (GLD)", strategie=mit_zweitem_filter, params={"kurz": 20}, gitter=gitter)
        self.assertIsNotNone(rp.holdout_oeffnen("Ruecksetzer (GLD)", **oeffnen))
        self.drei_varianten()
        self.assertIsNotNone(rp.holdout_oeffnen(self.NAME, **oeffnen))
        # Waere damals die Variante OHNE zweiten Filter geprueft worden, waere es dieselbe Wette gewesen
        tresor = self.d / rp.TRESOR
        eintraege = json.loads(tresor.read_text(encoding="utf-8"))
        eintraege = [dict(eintraege[0], params={"kurz": 0})]
        tresor.write_text(json.dumps(eintraege), encoding="utf-8")
        liste = json.loads((self.d / "f.json").read_text(encoding="utf-8"))
        liste["regeln"][self.NAME].pop("holdout")
        liste["regeln"][self.NAME].update(freigegeben=True, urteil="5/5 -> FREIGEGEBEN fuer Paper Trading")
        (self.d / "f.json").write_text(json.dumps(liste), encoding="utf-8")
        self.assertIsNone(rp.holdout_oeffnen(self.NAME, **oeffnen))
        self.assertIn('fuer die Regel "Ruecksetzer (GLD)" geoeffnet', " ".join(rp.bericht))

    def gespeichert_als(self, name):
        return json.loads((self.d / "f.json").read_text(encoding="utf-8"))["regeln"][name]

    def gesamt_lauf(self, regel):
        """Ein Gesamt-Lauf mit genau dieser Regel, bei dem die fuenf Pruefungen JEDE Regel freigeben wuerden."""
        rg.sammeln = lambda demo=False, nur=None: ([regel], [])
        alt_min, rp.MIN_PUNKTE = rp.MIN_PUNKTE, 0
        try:
            return rp.main(["--zufall", "10"])["regeln"][regel.name]
        finally:
            rp.MIN_PUNKTE = alt_min

    def test_geerbte_sperre_gilt_nur_solange_die_regel_dasselbe_tut(self):
        """Fund der dritten Gegenpruefung: Eine geerbte Sperre klebte fuer immer. Waehlte der Walk-Forward ein
        Jahr spaeter eine Variante, die etwas ganz anderes tut, blieb die Regel gesperrt 'als SMA 200 (GLD)',
        obwohl sie selbst nie einen Blick in den Holdout hatte."""
        self.drei_varianten()
        self.freigabe(sharpe_test=1.4)
        self.assertFalse(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")["bestanden"])
        name = "SMA 200 (mit zweitem Filter)"        # der Name passt zur Hypothese "SMA 200"

        def regel(gitter):
            return rg.Regel(name, "Grundregel", "GLD", mit_zweitem_filter, gitter, gitter[0], self.kurse)
        # Lauf 1: Die Regel kennt nur die Variante ohne zweiten Filter, also SMA 200. Sie erbt die Sperre.
        e = self.gesamt_lauf(regel([{"kurz": 0}]))
        self.assertFalse(e["freigegeben"])
        self.assertEqual((e["holdout"]["wie"], e["holdout"]["gleichlauf"]), (self.NAME, 1.0))
        self.assertNotIn("params", e["holdout"])                 # die Parameter der ANDEREN Regel gehoeren nicht her
        # Lauf 2: Jetzt gibt es auch die Varianten mit Filter, und der Walk-Forward waehlt eine davon. Die
        # Variante ohne Filter steht weiter im Gitter (hier mit winzigem Einsatz, damit sie nie gewaehlt wird).
        e = self.gesamt_lauf(regel([{"kurz": 20}, {"kurz": 40}, {"kurz": 0, "einsatz": 0.001}]))
        self.assertIn(e["params"], ({"kurz": 20}, {"kurz": 40}))             # Vorbedingung
        self.assertNotIn("holdout", e)
        self.assertTrue(e["freigegeben"])
        self.assertNotIn("Holdout", e["urteil"])
        text = "\n".join(rp.bericht)
        self.assertIn(f'Geerbte Sperre aufgehoben: {name} (war gesperrt als "{self.NAME}")', text)
        # Lauf 3: zurueck zur Variante ohne Filter - die Sperre ist wieder da
        e = self.gesamt_lauf(regel([{"kurz": 0}]))
        self.assertFalse(e["freigegeben"])
        self.assertEqual(e["holdout"]["wie"], self.NAME)
        # Lauf 4: Laesst sich nicht mehr vergleichen (der Tresor ist weg, die Quelle nicht geladen), haelt sie
        (self.d / rp.TRESOR).unlink()
        e = self.gesamt_lauf(regel([{"kurz": 20}, {"kurz": 40}]))
        self.assertFalse(e["freigegeben"])
        self.assertEqual(e["holdout"]["wie"], self.NAME)
        # Der EIGENE Blick einer Regel gilt dagegen fuer immer, egal was sie inzwischen waehlt
        self.assertFalse(self.gespeichert_als(self.NAME)["freigegeben"])
        self.assertNotIn("wie", self.gespeichert_als(self.NAME)["holdout"])

    def test_bestanden_gilt_fuer_die_gepruefte_fassung_nicht_fuer_den_namen(self):
        """Fund der Bestandsaufnahme vom 21.11.2026: 'Holdout bestanden' hing am Namen der Regel. Waehlte der
        Walk-Forward spaeter eine Variante, die etwas anderes tut, stand das Urteil unveraendert da, obwohl
        diese Fassung den Holdout nie gesehen hat. Die Sperre nach einem Durchfallen bleibt am Namen."""
        self.freigabe(sharpe_test=0.6)                           # noetig 0,30: Die Regel besteht
        self.assertTrue(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")["bestanden"])

        def regel(gitter):
            return rg.Regel(self.NAME, "Grundregel", "GLD", mit_zweitem_filter, gitter, gitter[0], self.kurse)
        # Lauf 1: anders gebaut, laeuft aber genau wie die gepruefte Fassung (ohne zweiten Filter = SMA 200)
        e = self.gesamt_lauf(regel([{"kurz": 0}]))
        self.assertTrue(e["urteil"].endswith(" | Holdout bestanden"))
        self.assertEqual(e["holdout_fassung"], {"urteil": "gleich", "gleichlauf": 1.0})
        self.assertNotIn("fruehere Fassung", "\n".join(rp.bericht))
        # Lauf 2: Der Walk-Forward waehlt jetzt eine Variante mit Filter. Sie tut etwas anderes.
        e = self.gesamt_lauf(regel([{"kurz": 20}, {"kurz": 40}, {"kurz": 0, "einsatz": 0.001}]))
        self.assertIn(e["params"], ({"kurz": 20}, {"kurz": 40}))             # Vorbedingung
        self.assertEqual(e["holdout_fassung"]["urteil"], "anders")
        self.assertLess(e["holdout_fassung"]["gleichlauf"], rp.HOLDOUT_GLEICHLAUF)
        self.assertIn(f" | {rp.FASSUNG_ANDERS} (Gleichlauf ", e["urteil"])
        self.assertFalse(e["urteil"].endswith(" | Holdout bestanden"))
        self.assertTrue(e["holdout"]["bestanden"])               # das Ergebnis von damals bleibt, wie es war
        self.assertEqual(e["holdout"]["params"], {"sma": 200})
        self.assertTrue(e["freigegeben"])                        # ueber die Freigabe entscheiden die fuenf Pruefungen
        text = "\n".join(rp.bericht)
        self.assertIn(f"HINWEIS: 'Holdout bestanden' gilt bei {self.NAME} nur fuer eine fruehere Fassung.", text)
        # Einen zweiten Blick bekommt die neue Fassung nicht: Die Tuer haengt weiter am Namen
        rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")
        self.assertEqual(len(v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()), 1)
        # Lauf 3: zurueck zur geprueften Fassung - das einfache 'bestanden' ist wieder da
        e = self.gesamt_lauf(regel([{"kurz": 0}]))
        self.assertTrue(e["urteil"].endswith(" | Holdout bestanden"))
        self.assertEqual(e["holdout_fassung"]["urteil"], "gleich")

    def test_gepruefte_fassung_ist_unklar_wenn_die_spur_von_damals_fehlt(self):
        self.freigabe(sharpe_test=0.6)
        self.assertTrue(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")["bestanden"])
        tresor = self.d / rp.TRESOR
        entw, _ = v.teile_holdout(self.kurse, rp.HOLDOUT_ANTEIL)
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200}, self.kurse)
        spuren = rp.spuren_der_varianten(regel, entw)
        self.assertEqual(rg.gepruefte_fassung(tresor, self.NAME, spuren, {"sma": 200}, 0.95),
                         {"urteil": "gleich", "gleichlauf": 1.0})
        unklar = {"urteil": "unklar", "gleichlauf": None}
        # Variante nicht im Gitter, keine Spur von heute, Regel ohne eigenen Blick, kein Tresor: immer "unklar"
        self.assertEqual(rg.gepruefte_fassung(tresor, self.NAME, spuren, {"sma": 150}, 0.95), unklar)
        self.assertEqual(rg.gepruefte_fassung(tresor, self.NAME, None, {"sma": 200}, 0.95), unklar)
        self.assertEqual(rg.gepruefte_fassung(tresor, "Andere Regel", spuren, {"sma": 200}, 0.95), unklar)
        tresor.unlink()
        self.assertEqual(rg.gepruefte_fassung(tresor, self.NAME, spuren, {"sma": 200}, 0.95), unklar)

    def test_nachgebauter_tresor_sagt_nie_gleich(self):
        """Fund der Gegenpruefung vom 21.11.2026: Nach einem verlorenen Tresor wird der Eintrag mit den Spuren
        von HEUTE nachgebaut. Der Vergleich sah dann den heutigen Code mit sich selbst, sagte 'gleich' (1,0)
        und loeschte ein 'anders', das der Lauf davor richtig gefunden hatte."""
        self.freigabe(sharpe_test=0.6)
        self.assertTrue(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")["bestanden"])

        def umgebaut(daten, params):                 # dieselben Parameter, aber der Code rechnet etwas anderes
            return 1.0 - v.sma_strategie(daten, {"sma": 30})
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", umgebaut, [{"sma": 200}], {"sma": 200}, self.kurse)
        e = self.gesamt_lauf(regel)
        self.assertEqual(e["holdout_fassung"]["urteil"], "anders")              # Vorbedingung, Tresor noch da
        (self.d / rp.TRESOR).unlink()
        e = self.gesamt_lauf(regel)
        self.assertTrue(v.HoldoutTresor(self.d / rp.TRESOR).bisherige_blicke()[0].get("nachgebaut"))
        self.assertEqual(e["holdout_fassung"], {"urteil": "unklar", "gleichlauf": None})
        self.assertIn(f" | {rp.FASSUNG_UNKLAR}", e["urteil"])
        self.assertFalse(e["urteil"].endswith(" | Holdout bestanden"))
        # Das bleibt so in jedem weiteren Lauf. Nur "anders" laesst sich noch erkennen: Hier laeuft der Code
        # von heute anders als der vom Tag des Nachbaus.
        self.assertEqual(self.gesamt_lauf(regel)["holdout_fassung"]["urteil"], "unklar")
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200}, self.kurse)
        self.assertEqual(self.gesamt_lauf(regel)["holdout_fassung"]["urteil"], "anders")

    def test_eigener_bestandener_blick_verdeckt_keine_geerbte_sperre(self):
        """Fund der Gegenpruefung vom 21.11.2026 (bestand schon vorher): Regel X hat ihren eigenen Blick
        bestanden und waehlt spaeter genau die Wette, mit der Regel Y durchgefallen ist. Ohne eigenen Blick waere
        X gesperrt 'als Y'. Mit eigenem Blick wurde gar nicht erst gefragt, und X blieb freigegeben."""
        oeffnen = dict(eingabe=lambda frage: "OEFFNEN")
        self.freigabe(sharpe_test=1.4)                           # Y = SMA 200 faellt durch
        self.assertFalse(rp.holdout_oeffnen(self.NAME, **oeffnen)["bestanden"])
        x = "SMA 200 (mit zweitem Filter)"
        self.andere_regel(x, strategie=mit_zweitem_filter, params={"kurz": 20}, sharpe_test=-1.0)
        self.assertTrue(rp.holdout_oeffnen(x, **oeffnen)["bestanden"])         # X besteht mit kurz=20

        def regel(gitter):
            return rg.Regel(x, "Grundregel", "GLD", mit_zweitem_filter, gitter, gitter[0], self.kurse)
        # Lauf 1: X waehlt kurz=0, also genau SMA 200 = die durchgefallene Wette von Y
        e = self.gesamt_lauf(regel([{"kurz": 0}]))
        self.assertFalse(e["freigegeben"])
        self.assertEqual((e["holdout_geerbt"]["wie"], e["holdout_geerbt"]["gleichlauf"]), (self.NAME, 1.0))
        self.assertIn(f' | {rp.GEERBT_TROTZ_BESTANDEN} "{self.NAME}": gesperrt', e["urteil"])
        self.assertNotIn("FREIGEGEBEN", e["urteil"])
        self.assertTrue(e["holdout"]["bestanden"])               # der eigene Blick bleibt, wie er war
        self.assertNotIn("wie", e["holdout"])
        self.assertEqual(rg.blicke_ohne_tresor(self.gespeichert_als_liste(), self.d / rp.TRESOR), [])
        # Einen zweiten Blick gibt es weiter nicht
        self.assertIsNone(rp.holdout_oeffnen(x, **oeffnen))
        # Lauf 2: zurueck zur geprueften Variante: Die geerbte Sperre faellt weg, wie bei jeder geerbten Sperre
        e = self.gesamt_lauf(regel([{"kurz": 20}]))
        self.assertTrue(e["freigegeben"])
        self.assertNotIn("holdout_geerbt", e)
        self.assertTrue(e["urteil"].endswith(" | Holdout bestanden"))
        text = "\n".join(rp.bericht)
        self.assertIn(f'Geerbte Sperre aufgehoben: {x} (war gesperrt als "{self.NAME}")', text)
        self.assertIn("Holdout (bestanden) bleibt, wie er war. Einen zweiten Blick bekommt sie nicht.", text)
        self.assertNotIn("Einen eigenen Blick in den Holdout hatte sie nie", text)   # sie hatte ja einen
        # Lauf 3: wieder kurz=0, dann laesst sich der Tresor nicht lesen: Die Sperre haelt
        self.gesamt_lauf(regel([{"kurz": 0}]))
        (self.d / rp.TRESOR).unlink()
        e = self.gesamt_lauf(regel([{"kurz": 20}]))
        self.assertFalse(e["freigegeben"])
        self.assertEqual(e["holdout_geerbt"]["wie"], self.NAME)

    def gespeichert_als_liste(self):
        return json.loads((self.d / "f.json").read_text(encoding="utf-8"))

    def test_ohne_spuren_und_mit_anderen_parametern_ist_die_fassung_unklar(self):
        """Fund der Gegenpruefung vom 21.11.2026: Eine Liste von vor dem Update kennt keine 'holdout_fassung'.
        Konnte die Regel diesmal nicht geprueft werden und waehlt sie laut Liste eine andere Variante als die
        gepruefte, stand dort weiter das einfache 'Holdout bestanden'."""
        self.freigabe(sharpe_test=0.6)
        self.assertTrue(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")["bestanden"])
        liste = self.gespeichert_als_liste()
        liste["regeln"][self.NAME]["params"] = {"sma": 20}
        (self.d / "f.json").write_text(json.dumps(liste), encoding="utf-8")
        kurz = {t: df.iloc[:600] for t, df in self.kurse.items()}           # diesmal zu wenig Daten
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 20}], {"sma": 20}, kurz)
        e = self.gesamt_lauf(regel)
        self.assertIn("nicht neu geprueft seit", e["urteil"])                # Vorbedingung
        self.assertEqual(e["holdout_fassung"], {"urteil": "unklar", "gleichlauf": None})
        self.assertIn(f" | {rp.FASSUNG_UNKLAR}", e["urteil"])

    def test_gleichlauf_knapp_unter_der_grenze_steht_mit_drei_stellen_da(self):
        e = {"urteil": "5/5 -> FREIGEGEBEN fuer Paper Trading"}
        rp.holdout_eintragen(e, {"bestanden": True}, {"urteil": "anders", "gleichlauf": 0.947})
        self.assertTrue(e["urteil"].endswith(f"{rp.FASSUNG_ANDERS} (Gleichlauf 0.947)"))
        # Knapp unter der Grenze wird abgerundet, gerundet stuende dort die Grenze selbst (0,950)
        self.freigabe(sharpe_test=0.6)
        self.assertTrue(rp.holdout_oeffnen(self.NAME, eingabe=lambda frage: "OEFFNEN")["bestanden"])
        regel = rg.Regel(self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 200}], {"sma": 200}, self.kurse)
        spuren = rp.spuren_der_varianten(regel, v.teile_holdout(self.kurse, rp.HOLDOUT_ANTEIL)[0])
        for g, gezeigt in ((0.9496, 0.949), (0.947, 0.947), (0.95, 0.95), (0.9499999998, 0.949), (-0.3456, -0.346)):
            with mock.patch.object(v, "gleichlauf", return_value=g):
                f = rg.gepruefte_fassung(self.d / rp.TRESOR, self.NAME, spuren, {"sma": 200}, 0.95)
            self.assertEqual(f, {"urteil": "anders" if g < 0.95 else "gleich", "gleichlauf": gezeigt})

    WARNUNG = "ACHTUNG: In diesem Ordner gab es noch keinen Gesamt-Lauf (die Freigabe-Liste f.json fehlt)."

    def test_erster_lauf_ohne_gedaechtnis_dateien_warnt(self):
        """Fund der zweiten Gegenpruefung: Nach einem Umzug auf einen neuen Rechner (nur das Repo kopiert)
        waren Tresor, Freigabe-Liste und Versuchsbuch weg, und kein Wort stand im Bericht."""
        self.assertTrue(rp.gedaechtnis_fehlt())
        rp.main(["--zufall", "10"])
        text = "\n".join(rp.bericht)
        self.assertEqual(text.count(self.WARNUNG), 2)            # am Anfang und am Ende des Berichts
        self.assertEqual(text.count(f"Auch nicht da: {rp.TRESOR}, {rp.VERSUCHSBUCH}, {rp.STAND}."), 2)
        self.assertNotIn("Schon da:", text)
        self.assertIn("LAPTOP_EINRICHTEN.md", text)
        self.assertFalse(rp.gedaechtnis_fehlt())                 # der Lauf hat die Liste angelegt
        rp.main(["--zufall", "10"])
        self.assertNotIn("noch keinen Gesamt-Lauf", "\n".join(rp.bericht))
        # Mit kuenstlichen Kursen gibt es kein Gedaechtnis auf der Platte und deshalb auch keine Warnung
        for datei in self.d.iterdir():               # alles weg, auch der Ordner mit den eingefrorenen Kursen
            shutil.rmtree(datei) if datei.is_dir() else datei.unlink()
        rp.main(["--demo", "--zufall", "10"])
        self.assertNotIn("noch keinen Gesamt-Lauf", "\n".join(rp.bericht))
        self.assertTrue(rp.gedaechtnis_fehlt())                  # die Demo-Liste ist nicht die echte

    def test_warnung_bleibt_bis_zum_ersten_gesamt_lauf(self):
        """Fund der dritten Gegenpruefung: Die Warnung kam nur, solange ALLE Gedaechtnis-Dateien fehlten. Schon
        ein Teil-Lauf (--nur) legt Versuchsbuch und Stand an. Der Gesamt-Lauf danach, der die Freigaben
        vergibt, schwieg dann auf dem neuen Rechner."""
        rp.main(["--zufall", "10", "--nur", "Grundregel"])       # erst nur anschauen
        self.assertEqual("\n".join(rp.bericht).count(self.WARNUNG), 2)
        self.assertTrue((self.d / rp.VERSUCHSBUCH).exists() and (self.d / rp.STAND).exists())
        self.assertFalse((self.d / "f.json").exists())           # ein Teil-Lauf schreibt keine Liste
        self.assertTrue(rp.gedaechtnis_fehlt())
        rp.main(["--zufall", "10", "--nur", "Grundregel"])       # auch der zweite Teil-Lauf warnt
        self.assertEqual("\n".join(rp.bericht).count(self.WARNUNG), 2)
        rp.main(["--zufall", "10"])                              # und der erste Gesamt-Lauf
        text = "\n".join(rp.bericht)
        self.assertEqual(text.count(self.WARNUNG), 2)
        self.assertEqual(text.count(f"Auch nicht da: {rp.TRESOR}."), 2)
        self.assertEqual(text.count(f"Schon da: {rp.VERSUCHSBUCH}, {rp.STAND}."), 2)
        self.assertEqual(text.count("Versuchsbuch und Stand legt schon ein Teil-Lauf (--nur) an."), 2)
        rp.main(["--zufall", "10"])                              # danach gibt es die Liste: Ruhe
        self.assertNotIn("noch keinen Gesamt-Lauf", "\n".join(rp.bericht))

    def test_nur_der_tresor_vom_alten_rechner_genuegt_nicht(self):
        """Wer nur eine der Dateien mitgenommen hat, erfaehrt, welche hier noch fehlen."""
        (self.d / rp.TRESOR).write_text("[]", encoding="utf-8")
        self.assertTrue(rp.gedaechtnis_fehlt())
        zeilen = rp.gedaechtnis_warnung()
        self.assertEqual(zeilen[0], self.WARNUNG)
        self.assertEqual(zeilen[1], f"  Auch nicht da: {rp.VERSUCHSBUCH}, {rp.STAND}.")
        self.assertEqual(zeilen[2], f"  Schon da: {rp.TRESOR}.")
        self.assertFalse(any("Teil-Lauf" in z for z in zeilen))  # den Tresor legt kein Teil-Lauf an
        # Liegen alle drei anderen da, entfaellt die Zeile "Auch nicht da"
        for name in (rp.VERSUCHSBUCH, rp.STAND):
            (self.d / name).write_text("{}", encoding="utf-8")
        zeilen = rp.gedaechtnis_warnung()
        self.assertFalse(any("Auch nicht da" in z for z in zeilen))
        self.assertEqual(zeilen[1], f"  Schon da: {rp.TRESOR}, {rp.VERSUCHSBUCH}, {rp.STAND}.")
        self.assertTrue(zeilen[2].startswith("  Versuchsbuch und Stand legt schon ein Teil-Lauf (--nur) an."))
        # Mit der Freigabe-Liste ist es kein erster Lauf mehr
        self.freigabe(sharpe_test=0.6)
        self.assertFalse(rp.gedaechtnis_fehlt())

    def test_liste_da_aber_buch_und_stand_fehlen_gibt_einen_hinweis(self):
        """Kam beim Umzug nur die Freigabe-Liste mit, faellt die Luecke im Versuchsbuch nicht von selbst auf:
        Der Stand, der sie melden wuerde, fehlt dann auch. Dafuer steht ein Hinweis im Bericht."""
        hinweis = f"HINWEIS: Die Freigabe-Liste kennt 3 gezaehlte Versuche, hier liegen aber weder {rp.VERSUCHSBUCH}"
        self.drei_varianten()
        self.assertEqual(rp.main(["--zufall", "10"])["versuche_gezaehlt"], 3)
        rp.main(["--zufall", "10"])
        self.assertNotIn("gezaehlte Versuche, hier liegen aber", "\n".join(rp.bericht))   # alles da: kein Hinweis
        buch = v.Versuchsbuch(self.d / rp.VERSUCHSBUCH)
        for datei in (buch.pfad, buch.sicherung, self.d / rp.STAND):
            datei.unlink()
        self.regeln_setzen(seed=4)                               # nur noch eine Variante
        inhalt = rp.main(["--zufall", "10"])
        text = "\n".join(rp.bericht)
        self.assertEqual(text.count(hinweis), 2)                 # am Anfang und am Ende des Berichts
        self.assertNotIn("Versuchsbuch ist unvollstaendig", text)                # ein Hinweis, keine Sperre
        self.assertEqual(inhalt["versuche_gezaehlt"], 1)         # die Zaehlung hat neu begonnen
        rp.main(["--zufall", "10"])                              # danach liegen Buch und Stand wieder da
        self.assertNotIn("gezaehlte Versuche, hier liegen aber", "\n".join(rp.bericht))
        # Fehlt nur das Buch (mit Sicherung), meldet der Stand die Luecke selbst: Sperre statt Hinweis
        self.drei_varianten()
        rp.main(["--zufall", "10"])
        for datei in (buch.pfad, buch.sicherung):
            datei.unlink()
        self.regeln_setzen(seed=4)
        rp.main(["--zufall", "10"])
        text = "\n".join(rp.bericht)
        self.assertIn("Versuchsbuch ist unvollstaendig", text)
        self.assertNotIn("gezaehlte Versuche, hier liegen aber", text)
        # Hat die Liste noch nichts gezaehlt, fehlt auch nichts
        self.assertEqual(rp.zaehlung_fehlt({"stand_datei": rp.STAND, "versuche_gezaehlt": 0}, 0), [])
        self.assertEqual(rp.zaehlung_fehlt({"versuche_gezaehlt": 7}, 0), [])     # aeltere Liste: dort sperrt der Stand

    def test_schalter_in_main(self):
        from unittest import mock
        self.freigabe(sharpe_test=0.6)
        with mock.patch("builtins.input", return_value="OEFFNEN"):
            h = rp.main(["--holdout", self.NAME])
        self.assertTrue(h["bestanden"])
        self.assertFalse((self.d / rp.VERSUCHSBUCH).exists())    # die fuenf Pruefungen liefen dabei nicht


class TestAlteHoldoutTueren(unittest.TestCase):
    """Die aelteren Pruefprogramme oeffnen den Holdout mit echten Daten nicht mehr."""

    def test_funktion(self):
        self.assertIsNone(v.holdout_tuer_pruefen(demo=True))     # kuenstliche Daten: Funktionstest erlaubt
        with self.assertRaises(SystemExit) as ex:
            v.holdout_tuer_pruefen(demo=False)
        self.assertIn("regeln_pruefen.py --holdout", str(ex.exception))

    def test_alle_fuenf_programme_brechen_sofort_ab(self):
        import sys
        from unittest import mock

        import makro_starten
        import signale_validieren
        import validierung_starten
        from alternativ import starten as alt_starten
        from geopolitik import geopolitik_starten

        def darf_nicht_laden(*a, **k):
            raise AssertionError("es wurden Daten geladen, obwohl der Holdout zu bleiben muss")
        faelle = [
            (signale_validieren.main, [], mock.patch.object(signale_validieren.s, "lade_daten", darf_nicht_laden)),
            (validierung_starten.main, [], mock.patch.object(validierung_starten, "lade", darf_nicht_laden)),
            (makro_starten.main, [], mock.patch.object(makro_starten, "lade", darf_nicht_laden)),
            (alt_starten.main, [["--holdout", "76b Oel-Knappheit (USO)"]],
             mock.patch.object(alt_starten, "lade", darf_nicht_laden)),
            (geopolitik_starten.main, [["--validieren", "--holdout"]],
             mock.patch.object(geopolitik_starten, "abschnitt_handel", darf_nicht_laden)),
        ]
        for haupt, argumente, sperre in faelle:
            with self.subTest(programm=haupt.__module__), sperre, \
                    mock.patch.object(sys, "argv", ["programm.py", "--holdout", "X"]):
                with self.assertRaises(SystemExit) as ex:
                    haupt(*argumente)
                self.assertIn("nur noch ueber EINE Tuer", str(ex.exception))


class TestLaufzettel(unittest.TestCase):
    """Fahrplan vom 21.11.2026, Punkt 5: Jeder Prueflauf haelt fest, womit er gerechnet hat, und friert die Kurse
    ein. Mit --kurse-von laesst er sich spaeter genau nachrechnen, auch wenn Yahoo die alten Kurse inzwischen
    geaendert hat. Die Nachrechnung ist nur zum Anschauen: Sie aendert keine Datei der Pruefung."""
    NAME = "SMA 200 (GLD)"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln
        rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = self.d, self.d / "f.json", self.d / "f_demo.json"
        self.geladen = []
        self.regeln_setzen(seed=4)

    def tearDown(self):
        rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO, rg.sammeln = self.alt
        self.tmp.cleanup()

    def regel(self, seed, name=None, tage=3000):
        kurse = demo_daten(["GLD"], "2005-01-03", tage=tage, seed=seed)
        return rg.Regel(name or self.NAME, "Grundregel", "GLD", v.sma_strategie, [{"sma": 150}, {"sma": 200}],
                        {"sma": 200}, kurse)

    def regeln_setzen(self, seed, *weitere):
        regeln = [self.regel(seed), *weitere]

        def sammeln(demo=False, nur=None):
            self.geladen.append(nur)
            return list(regeln), []
        rg.sammeln = sammeln

    def lauf(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()):
            return rp.main([*argv])

    def zettel(self, datei=None):
        return lz.lese(self.d / (datei or lz.DATEI))

    def dateien(self):
        """Inhalt aller Dateien der Pruefung (ohne Laufzettel, Archiv und Berichte): Was eine Nachrechnung nie
        veraendern darf."""
        return {p.name: p.read_bytes() for p in self.d.iterdir() if p.is_file()
                and not p.name.startswith(("laufzettel", "regeln_bericht"))}

    def test_gesamt_lauf_schreibt_den_zettel_und_friert_die_kurse_ein(self):
        inhalt = self.lauf("--zufall", "10")
        kennung = inhalt["laufzettel"]
        self.assertRegex(kennung, r"^P\d{6}-\d{6}-[0-9a-f]{4}$")
        lauf = self.zettel()[kennung]
        start, ende = lauf["start"], lauf["ende"]
        self.assertEqual((start["art_des_laufs"], start["kuenstlich"], start["zufall"]), ("Gesamt-Lauf", False, 10))
        self.assertEqual(start["kosten"], dataclasses.asdict(rp.KOSTEN))
        daten = start["regeln"][self.NAME]["daten"]["GLD"]
        self.assertEqual((daten["zeilen"], daten["von"]), (3000, "2005-01-03"))
        self.assertEqual(daten["abdruck"], lz.abdruck(rg.sammeln()[0][0].daten["GLD"]))
        self.assertTrue((self.d / lz.ARCHIV / daten["datei"]).exists())
        self.assertEqual(lz.pruefen(start, self.d / lz.ARCHIV), [])
        self.assertEqual(ende["regeln"][self.NAME]["werte"], inhalt["regeln"][self.NAME]["werte"])
        self.assertEqual(ende["regeln"][self.NAME]["params"], inhalt["regeln"][self.NAME]["params"])
        self.assertEqual(json.loads((self.d / "f.json").read_text(encoding="utf-8"))["laufzettel"], kennung)
        self.assertIn(f"Laufzettel {kennung}: Code, Einstellungen", "\n".join(rp.bericht))
        # Ein zweiter Lauf mit denselben Kursen legt nichts doppelt ab
        self.lauf("--zufall", "10")
        self.assertEqual(len(self.zettel()), 2)
        self.assertEqual(len(list((self.d / lz.ARCHIV).iterdir())), 1)

    def test_nachrechnung_liefert_die_zahlen_von_damals_und_aendert_keine_datei(self):
        damals = self.lauf("--zufall", "10")
        kennung = damals["laufzettel"]
        self.regeln_setzen(seed=5)                   # Yahoo liefert heute andere Kurse fuer dieselbe Zeit
        heute = self.lauf("--zufall", "10")
        self.assertNotEqual(heute["regeln"][self.NAME]["werte"]["sharpe_oos"],
                            damals["regeln"][self.NAME]["werte"]["sharpe_oos"])      # Vorbedingung des Tests
        (self.d / rp.TRESOR).write_text("[]", encoding="utf-8")
        vorher, geladen = self.dateien(), len(self.geladen)
        # Mit einer anderen Zahl von Zufallslaeufen aufgerufen: Die Nachrechnung nimmt die von damals
        nach = self.lauf("--kurse-von", kennung, "--zufall", "20")
        self.assertEqual(len(self.geladen), geladen + 1)
        for k in rp.FESTE_WERTE:
            self.assertEqual(nach["regeln"][self.NAME]["werte"][k], damals["regeln"][self.NAME]["werte"][k], k)
        self.assertEqual(nach["regeln"][self.NAME]["params"], damals["regeln"][self.NAME]["params"])
        self.assertEqual(self.dateien(), vorher)     # Freigabe-Liste, Versuchsbuch, Stand und Tresor unveraendert
        text = "\n".join(rp.bericht)
        self.assertIn(f"NACHRECHNUNG von Lauf {kennung}: 1 von 1 Regeln des Laufs liefern dieselbe Variante", text)
        self.assertIn("Kurse, Code und Umgebung sind dieselben. Das Ergebnis ist damit nachgerechnet.", text)
        self.assertTrue((self.d / "regeln_bericht_nachrechnung.txt").exists())
        self.assertNotIn("TEIL-LAUF", text)
        neu = self.zettel()[nach["laufzettel"]]["start"]
        self.assertEqual((neu["art_des_laufs"], neu["kurse_von"], neu["zufall"]), ("Nachrechnung", kennung, 10))
        self.assertEqual(neu["regeln"][self.NAME]["daten"]["GLD"]["abdruck"],
                         self.zettel()[kennung]["start"]["regeln"][self.NAME]["daten"]["GLD"]["abdruck"])

    def test_abweichung_und_geaenderter_code_stehen_im_bericht(self):
        kennung = self.lauf("--zufall", "10")["laufzettel"]
        zeilen = (self.d / lz.DATEI).read_text(encoding="utf-8").splitlines()
        ende = json.loads(zeilen[-1])
        ende["regeln"][self.NAME]["werte"]["sharpe_oos"] = 9.99            # so stand es damals angeblich
        start = json.loads(zeilen[0])
        start["code"]["regeln.py"] = "000000000000"
        (self.d / lz.DATEI).write_text(json.dumps(start) + "\n" + json.dumps(ende) + "\n", encoding="utf-8")
        self.lauf("--kurse-von", kennung)
        text = "\n".join(rp.bericht)
        self.assertIn("0 von 1 Regeln des Laufs liefern dieselbe Variante", text)
        self.assertIn(f"{self.NAME}: sharpe_oos damals 9.99, heute", text)
        self.assertIn("Der Code ist seit damals anders (geaendert: regeln.py).", text)
        self.assertNotIn("Das Ergebnis ist damit nachgerechnet", text)

    def test_unbekannte_kennung_bricht_ab_bevor_etwas_geladen_wird(self):
        with self.assertRaises(SystemExit) as abbruch:
            self.lauf("--kurse-von", "P000000-000000-0000")
        self.assertIn("Den Laufzettel P000000-000000-0000 gibt es nicht", str(abbruch.exception))
        self.assertEqual(self.geladen, [])
        self.assertFalse((self.d / rp.VERSUCHSBUCH).exists())
        for falsch in (["--demo"], ["--nur", "Grundregel"], ["--holdout", self.NAME], ["--vergessen", "x"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.lauf("--kurse-von", "P1", *falsch)
        self.assertEqual(self.geladen, [])

    def test_fehlende_kurse_und_neue_regeln_werden_genannt(self):
        kennung = self.lauf("--zufall", "10")["laufzettel"]
        self.regeln_setzen(4, self.regel(6, name="Neue Regel"))
        self.lauf("--kurse-von", kennung)
        text = "\n".join(rp.bericht)
        self.assertIn("nicht nachrechenbar: Neue Regel: stand nicht im Lauf", text)
        self.assertNotIn("Neue Regel   [", text)                          # sie wurde nicht gerechnet
        self.assertIn("1 von 1 Regeln des Laufs liefern dieselbe Variante", text)
        for datei in (self.d / lz.ARCHIV).iterdir():
            datei.unlink()
        with self.assertRaises(SystemExit) as abbruch:
            self.lauf("--kurse-von", kennung)
        self.assertIn("Keine Regel von heute laesst sich mit den Kursen", str(abbruch.exception))
        self.assertIn(f"{self.NAME}: GLD_", str(abbruch.exception))
        self.assertIn("fehlt im Ordner kurse_archiv", str(abbruch.exception))

    def test_nachgerechnet_heisst_nur_es_wenn_jede_regel_des_laufs_verglichen_wurde(self):
        """Fund der Gegenpruefung zu Etappe 3: Fehlte eine Regel des alten Laufs heute oder liess sich ihr Archiv
        nicht zurueckholen, zaehlte sie nicht mit. Der Bericht sagte dann '1 von 1 ... damit nachgerechnet'."""
        zweite = self.regel(7, name="Zweite Regel")
        self.regeln_setzen(4, zweite)
        kennung = self.lauf("--zufall", "10")["laufzettel"]
        start = self.zettel()[kennung]["start"]
        (self.d / lz.ARCHIV / start["regeln"]["Zweite Regel"]["daten"]["GLD"]["datei"]).unlink()
        self.lauf("--kurse-von", kennung)
        text = "\n".join(rp.bericht)
        self.assertIn("1 von 2 Regeln des Laufs liefern dieselbe Variante", text)
        self.assertIn("  Nicht nachgerechnet:\n    Zweite Regel: GLD_", text)
        self.assertNotIn("Das Ergebnis ist damit nachgerechnet", text)
        self.regeln_setzen(4)                        # die zweite Regel gibt es heute gar nicht mehr
        self.lauf("--kurse-von", kennung)
        text = "\n".join(rp.bericht)
        self.assertIn("1 von 2 Regeln des Laufs", text)
        self.assertIn("    Zweite Regel: heute nicht geladen (umbenannt, entfernt oder Quelle aus)", text)
        self.assertNotIn("Das Ergebnis ist damit nachgerechnet", text)

    def test_zettel_der_sich_nicht_schreiben_laesst_steht_nirgends(self):
        """Fund der Gegenpruefung zu Etappe 3: Liess sich laufzettel.jsonl nicht schreiben, stand die Kennung
        trotzdem in der Freigabe-Liste und jeden Abend im Abendbericht, und --kurse-von fand sie nicht."""
        (self.d / lz.DATEI).mkdir()
        inhalt = self.lauf("--zufall", "10")
        self.assertIsNone(inhalt["laufzettel"])
        self.assertIsNone(json.loads((self.d / "f.json").read_text(encoding="utf-8"))["laufzettel"])
        text = "\n".join(rp.bericht)
        self.assertIn("HINWEIS: Der Laufzettel liess sich nicht schreiben", text)
        self.assertNotIn("sind festgehalten", text)

    def test_uebernommene_regel_nennt_ihren_eigenen_lauf_und_wird_nicht_verglichen(self):
        """Fund der Gegenpruefung vom 21.11.2026: Konnte eine freigegebene Regel nicht neu geprueft werden,
        stand ihr alter Eintrag mit den Werten des frueheren Laufs im Ergebnis des neuen Laufzettels. Die
        Nachrechnung meldete dann eine Abweichung, obwohl sie den Lauf genau wiederholt hatte. Und die Liste
        nannte fuer die Regel den neuen Lauf, obwohl ihre Variante aus dem alten stammte."""
        k1 = self.lauf("--zufall", "10")["laufzettel"]
        liste = json.loads((self.d / "f.json").read_text(encoding="utf-8"))
        self.assertEqual(liste["regeln"][self.NAME]["laufzettel"], k1)
        liste["regeln"][self.NAME]["freigegeben"] = True         # damit der alte Eintrag stehen bleibt
        (self.d / "f.json").write_text(json.dumps(liste), encoding="utf-8")
        kurz = self.regel(4, tage=600)                           # diesmal zu wenig Daten
        rg.sammeln = lambda demo=False, nur=None: ([kurz], [])
        inhalt = self.lauf("--zufall", "10")
        k2, e = inhalt["laufzettel"], inhalt["regeln"][self.NAME]
        self.assertIn("nicht neu geprueft seit", e["urteil"])                 # Vorbedingung
        self.assertNotEqual(k2, k1)
        self.assertEqual(e["laufzettel"], k1)
        ende = self.zettel()[k2]["ende"]["regeln"][self.NAME]
        self.assertEqual((ende["uebernommen"], ende["laufzettel"], "werte" in ende), (True, k1, False))
        self.lauf("--kurse-von", k2)
        text = "\n".join(rp.bericht)
        self.assertNotIn("Abweichend", text)
        self.assertIn(f"    {self.NAME}: Eintrag aus Lauf {k1}", text)
        self.assertIn("Der Lauf hat keine Regel selbst geprueft. Es gibt nichts nachzurechnen.", text)
        self.assertNotIn("damit nachgerechnet", text)

    def test_ergebnis_kommt_erst_nach_der_liste_und_ein_fehler_dabei_steht_im_bericht(self):
        """Fund der Gegenpruefung vom 21.11.2026: Liess sich das Ergebnis nicht schreiben, schwieg der Bericht,
        und der Lauf, nach dem gehandelt wird, sah aus wie abgebrochen. Umgekehrt hatte ein Lauf, der beim
        Schreiben der Freigabe-Liste abbrach, schon ein Ergebnis im Zettel."""
        import auftragsbuch as ab
        echt = ab.Auftragsbuch.schreibe

        def schreibe(buch, art, **felder):
            if art != lz.ENDE:
                return echt(buch, art, **felder)
            alt, buch.datei = buch.datei, self.d                # ein Ordner: Schreiben scheitert mit OSError
            try:
                return echt(buch, art, **felder)
            finally:
                buch.datei = alt
        with mock.patch.object(ab.Auftragsbuch, "schreibe", schreibe):
            k = self.lauf("--zufall", "10")["laufzettel"]
        self.assertIsNone(self.zettel()[k]["ende"])
        self.assertEqual(json.loads((self.d / "f.json").read_text(encoding="utf-8"))["laufzettel"], k)
        self.assertIn(f"Der Lauf {k} hat zu Ende gerechnet, steht im Laufzettel aber als 'ohne Ergebnis'.",
                      "\n".join(rp.bericht))
        # Bricht der Lauf beim Schreiben der Liste ab, hat sein Zettel kein Ergebnis
        echt_sicher = v.schreibe_sicher

        def sicher(pfad, text, *a, **k):
            if Path(pfad).name == "f.json":
                raise PermissionError("gesperrt")
            return echt_sicher(pfad, text, *a, **k)
        with mock.patch.object(v, "schreibe_sicher", sicher), self.assertRaises(SystemExit):
            self.lauf("--zufall", "10")
        neu = [z for kennung, z in self.zettel().items() if kennung != k]
        self.assertEqual([z["ende"] for z in neu], [None])

    def test_demo_und_teil_lauf(self):
        """Kuenstliche Kurse kommen in eine eigene Datei und werden nicht eingefroren. Auch ein Teil-Lauf hat
        einen Zettel."""
        self.lauf("--demo", "--zufall", "10")
        self.assertEqual([z["start"]["art_des_laufs"] for z in self.zettel(lz.DATEI_DEMO).values()], ["kuenstlich"])
        self.assertFalse((self.d / lz.DATEI).exists())
        self.assertFalse((self.d / lz.ARCHIV).exists())
        self.lauf("--zufall", "10", "--nur", "Grundregel")
        self.assertEqual([z["start"]["art_des_laufs"] for z in self.zettel().values()], ["Teil-Lauf"])

    def test_ein_fehler_im_zettel_stoppt_die_pruefung_nicht(self):
        with mock.patch.object(lz, "neu", side_effect=OSError("Platte voll")):
            inhalt = self.lauf("--zufall", "10")
        self.assertIsNone(inhalt["laufzettel"])
        self.assertIn("Kein Laufzettel fuer diesen Lauf (OSError: Platte voll)", "\n".join(rp.bericht))
        self.assertIn(self.NAME, json.loads((self.d / "f.json").read_text(encoding="utf-8"))["regeln"])


if __name__ == "__main__":
    unittest.main()
