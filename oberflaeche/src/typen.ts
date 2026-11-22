// So sieht daten.json aus. Geschrieben wird sie von oberflaeche_daten.py (Python).
// Wenn du dort ein Feld hinzufuegst, traegst du es hier auch ein - dann hilft dir
// TypeScript beim Tippen und meldet Fehler, bevor du die Seite oeffnest.

export type Zahl = number | null; // null = "kein Wert" (in Python: NaN oder None)

/** Eine Zeile einer Kurve: Datum plus beliebig viele Linien, z. B. {datum, "SMA 200": 1.4} */
export type KurvenPunkt = { datum: string } & Record<string, Zahl | string>;

export interface Kennzahlen {
  CAGR: Zahl;
  Vola: Zahl;
  Sharpe: Zahl;
  MaxDD: Zahl;
  Tage: Zahl;
}

/** Jeder Abschnitt ist entweder ok (mit daten) oder hat einen Fehler. */
export type Abschnitt<T> =
  | { ok: true; daten: T; sekunden: number }
  | { ok: false; fehler: string; details: string; sekunden: number };

export interface TestDatei {
  datei: string;
  anzahl: number;
  fehlgeschlagen: number;
  ok: boolean;
  sekunden: number;
  ausgabe: string;
}

// ---- status/bausteine.json (Bestandsaufnahme der 90 Bausteine) ----
export interface Kategorie {
  id: string;
  name: string;
  bereich: string;
  ort: string;
  tests?: { anzahl: number; ergebnis: string } | null;
}
export interface Baustein {
  nr: number | null;
  id?: string;
  kategorie: string;
  name: string;
  zustand: string;
  datei?: string | null;
  braucht?: string | null;
  notiz?: string | null;
}
export interface Status {
  stand: string;
  zustaende: Record<string, string>;
  kategorien: Kategorie[];
  bausteine: Baustein[];
}

export interface Backtest {
  ticker: string;
  sma_tage: number;
  von: string;
  bis: string;
  holdout_ab: string | null;   // nur mit echten Kursen: Ab hier bleibt der Holdout zu
  trades: number;
  kennzahlen: Record<string, Kennzahlen>;
  kurve: KurvenPunkt[];
  kurs: KurvenPunkt[];
}

export interface Risiko {
  werte: Record<string, string>;
  start_kapital: number;
  von: string;
  bis: string;
  holdout_ab: string | null;
  trades: number | null;
  kennzahlen: Record<string, Kennzahlen>;
  kurve: KurvenPunkt[];
  drawdown: KurvenPunkt[];
  eingriffe: { art: string; anzahl: number }[];
  protokoll_ende: string[];
  einstellungen: Record<string, Zahl | string>;
}

export interface SignalZeile extends Partial<Kennzahlen> {
  signal: string;
  parameter?: string;
  trades?: number;
  investiert?: Zahl;
  fehler?: string;
}
export interface Signale {
  lagebild: Record<string, string | Zahl>;
  holdout_ab: string;
  tabelle: SignalZeile[];
  kurve: KurvenPunkt[];
  gold: KurvenPunkt[];
}

export interface Validierung {
  werte: string[];
  entwicklung: string;
  holdout_ab: string;
  walk_forward: {
    Training: string;
    Test: string;
    bester_Param: string;
    Sharpe_Training: Zahl;
    Sharpe_Test: Zahl;
  }[];
  effizienz: Zahl;
  parameter_stabil: boolean;
  kurve: KurvenPunkt[];
  kosten_stress: { stufe: string; CAGR: Zahl; Sharpe: Zahl; MaxDD: Zahl }[];
  monte_carlo: Record<string, Zahl>;
  histogramm: { von: Zahl; bis: Zahl; anzahl: number }[];
  signifikanz: { test: string; p: Zahl; signifikant: boolean; beschreibung: string }[];
  pruefungen: { name: string; ok: boolean }[];
}

export interface Paper {
  notaus: boolean;
  kaufsperre?: boolean;
  konto: KurvenPunkt[];
  protokoll: Record<string, string | number | null>[];
  zustand: Record<string, unknown> | null;
}

export interface Bericht {
  datei: string;
  geaendert: string;
  text: string;
}

export interface ArgosDaten {
  erzeugt: string;
  demo: boolean;
  abschnitte: {
    tests?: Abschnitt<{ dateien: TestDatei[] }>;
    status?: Abschnitt<Status | null>;
    backtest?: Abschnitt<Backtest>;
    risiko?: Abschnitt<Risiko>;
    signale?: Abschnitt<Signale>;
    validierung?: Abschnitt<Validierung>;
    paper?: Abschnitt<Paper>;
    berichte?: Abschnitt<Bericht[]>;
  };
}
