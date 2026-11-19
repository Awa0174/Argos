"""
Tests fuer dubletten.py (Idee 43). Laufen ohne Internet.
Start:  python -m unittest nachrichten.test_dubletten -v
"""
import random
import time
import unittest

from nachrichten import dubletten as du
from nachrichten.meldung import Meldung

TEXT = ("The Federal Reserve raised its benchmark interest rate by 0.25 percentage points on Wednesday "
        "to a range of 5.25 to 5.5 percent, citing persistent inflation and a strong labour market.")


def m(text, quelle="reuters.com", zeit="2026-11-19T19:00:00Z", titel="Fed decision", sprache="en"):
    return Meldung(titel=titel, quelle=quelle, veroeffentlicht=zeit, text=text, sprache=sprache)


class Dubletten(unittest.TestCase):
    def test_kopie_und_ergaenzte_kopie_sind_eine_gruppe(self):
        ms = [m(TEXT, "yahoo.com", "2026-11-19T19:10:00Z"),
              m(TEXT),                                                       # Original (frueher)
              m(TEXT + " Stocks fell after the announcement.", "cnbc.com", "2026-11-19T19:20:00Z")]
        tab = du.finde_dubletten(ms)
        self.assertEqual(tab["gruppe"].nunique(), 1)
        self.assertEqual(tab.loc[tab["ist_original"], "id"].item(), ms[1].id)
        self.assertTrue((tab["gruppengroesse"] == 3).all())

    def test_andere_zahl_ist_andere_nachricht(self):
        ms = [m(TEXT), m(TEXT.replace("0.25", "0.5"), "x.com")]
        self.assertEqual(du.finde_dubletten(ms)["gruppe"].nunique(), 2)

    def test_tagesmeldung_mit_neuen_zahlen_ist_keine_dublette(self):
        a = m("Gold price today: gold trades at 2,650.40 dollars per ounce, up 0.8 percent.", zeit="2026-11-18T10:00:00Z")
        b = m("Gold price today: gold trades at 2,671.10 dollars per ounce, up 0.6 percent.", zeit="2026-11-19T10:00:00Z")
        self.assertEqual(du.finde_dubletten([a, b])["gruppe"].nunique(), 2)

    def test_zeitfenster(self):
        ms = [m(TEXT), m(TEXT, "x.com", "2026-11-25T19:00:00Z")]
        self.assertEqual(du.finde_dubletten(ms)["gruppe"].nunique(), 2)

    def test_verschiedene_themen(self):
        ms = [m(TEXT), m("Gold prices hit a record high as investors fled to safe havens amid conflict.", "y.com")]
        self.assertEqual(du.finde_dubletten(ms)["gruppe"].nunique(), 2)

    def test_kurze_texte_werden_nie_zusammengelegt(self):
        ms = [Meldung(titel="Gold", quelle="a.com", veroeffentlicht="2026-11-19T10:00:00Z"),
              Meldung(titel="Gold", quelle="b.com", veroeffentlicht="2026-11-19T10:05:00Z")]
        self.assertEqual(du.finde_dubletten(ms)["gruppe"].nunique(), 2)

    def test_nur_originale(self):
        ms = [m(TEXT), m(TEXT, "a.com", "2026-11-19T19:05:00Z"), m(TEXT, "b.com", "2026-11-19T19:06:00Z")]
        self.assertEqual([x.id for x in du.nur_originale(ms)], [ms[0].id])

    def test_erstfassung_haengt_nur_von_frueheren_ab(self):
        a = m("Gold rallies as dollar weakens and traders bet on rate cuts in December at the Fed.", "a.com", "2026-11-19T10:00:00Z")
        b = m("Oil slumps as OPEC signals higher output and demand worries weigh on crude markets today.", "b.com", "2026-11-19T10:01:00Z")
        bruecke = m(a.text + " " + b.text, "c.com", "2026-11-19T11:00:00Z")
        voll = du.finde_dubletten([a, b, bruecke], schwelle=0.45).set_index("id")
        self.assertTrue(voll.loc[a.id, "erstfassung"] and voll.loc[b.id, "erstfassung"])
        self.assertFalse(voll.loc[bruecke.id, "erstfassung"])

    def test_leere_liste(self):
        self.assertEqual(len(du.finde_dubletten([])), 0)

    def test_minhash_schaetzt_jaccard(self):
        rnd = random.Random(3)
        a = {f"w{i}" for i in range(400)}
        b = set(rnd.sample(sorted(a), 300)) | {f"x{i}" for i in range(100)}   # Jaccard = 300/500 = 0.6
        sig = du.minhash_signaturen([a, b], anzahl=256)
        schaetzung = float((sig[0] == sig[1]).mean())
        self.assertAlmostEqual(schaetzung, 0.6, delta=0.08)

    def test_lsh_gleiches_ergebnis_wie_exakt_und_schnell(self):
        rnd = random.Random(7)
        woerter = [f"wort{i}" for i in range(3000)]
        ms = []
        for g in range(150):                         # 150 Geschichten, je 1-4 Kopien
            text = " ".join(rnd.choices(woerter, k=60))
            for k in range(rnd.randint(1, 4)):
                t = text if k == 0 else text + " " + " ".join(rnd.choices(woerter, k=3))
                ms.append(m(t, f"q{g}-{k}.com", f"2026-11-19T{10 + k}:00:00Z", titel=f"T{g}"))
        exakt = du.finde_dubletten(ms, exakt_bis=10_000)
        start = time.perf_counter()
        lsh = du.finde_dubletten(ms, exakt_bis=0)
        dauer = time.perf_counter() - start
        self.assertEqual(exakt["gruppe"].nunique(), 150)
        self.assertEqual(list(exakt["gruppe"]), list(lsh["gruppe"]))
        self.assertLess(dauer, 20)


if __name__ == "__main__":
    unittest.main()
