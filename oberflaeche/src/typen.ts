// So sieht daten.json aus. Geschrieben wird sie von oberflaeche_daten.py (Python).
// Wenn du dort ein Feld hinzufuegst, traegst du es hier auch ein - dann hilft dir
// TypeScript beim Tippen und meldet Fehler, bevor du die Seite oeffnest.

export type Zahl = number | null; // null = "kein Wert" (in Python: NaN oder None)

/** Eine Zeile einer Kurve: Datum plus beliebig viele Linien, z. B. {datum, Equity: 10000} */
export type KurvenPunkt = { datum: string } & Record<string, Zahl | string>;

/** Jeder Abschnitt ist entweder ok (mit daten) oder hat einen Fehler. */
export type Abschnitt<T> =
  | { ok: true; daten: T; sekunden: number }
  | { ok: false; fehler: string; details: string; sekunden: number };

// ---- Seite Heute ----
export interface Auffaelligkeit { stufe: string; text: string }
export interface SymbolHeute {
  symbol: string;
  letzte_kerze: string | null;
  schluss: Zahl;
  investiert: boolean | null;
  status: string | null;
}
export interface LetzterLauf {
  lauf_id: string;
  tag: string;
  modus: string;
  zeit_start: string;
  zeit_ende: string;
  konto: { demo: boolean | null; waehrung: string | null; equity: Zahl };
  regeln_heute: { entschieden?: string[]; schatten?: number; stimmen?: number };
  symbole: SymbolHeute[];
  positionen: number;
  kaufsperre_grund: string;
  notaus_grund: string;
  auffaelligkeiten: Auffaelligkeit[];
}
export interface RegelHeute {
  regel: string;
  kern: boolean;
  freigegeben: boolean;
  uebung: boolean;
  investiert: boolean;
  maerkte: number;
  maerkte_investiert: number;
  datenstand: string;
}
export interface Heute {
  ampel: { farbe: "rot" | "gelb" | "gruen"; gruende: string[] };
  notaus: boolean;
  kaufsperre: boolean;
  lauf: LetzterLauf | null;
  verlauf: { tag: string; lauf_id: string; modus: string; achtung: number; hinweise: number; equity: Zahl }[];
  schatten: { lauf: string; regeln: RegelHeute[] } | null;
}

// ---- Seite Kern ----
export interface KernRegel {
  regel: string;
  kern: boolean;
  freigegeben: string | null;   // "ja", "Uebung" oder "-"
  tage: number | null;
  rendite: Zahl;
  halten: Zahl;
  sharpe: Zahl;
  sharpe_halten: Zahl;
  unsicherheit: Zahl;
  maerkte: number | null;
  von: string | null;
  bis: string | null;
  hinweis: string;
}
export interface Kern {
  regeln: KernRegel[];
  hinweise: string[];
  min_tage: number;
  kern_namen?: string[];
}

// ---- Seite Paper & Risiko ----
export interface Auftrag {
  zeit: string;
  lauf_id: string;
  auftrag_id: string;
  symbol: string;
  aktion: string;
  menge: Zahl;
  kurs: Zahl;
  stop: Zahl;
  grund: string;
  klasse?: string;
  text?: string;
  retcode?: Zahl;
  kommentar?: string;
  abgleich?: string;
}
export interface Paper {
  notaus: boolean;
  kaufsperre: boolean;
  konto: KurvenPunkt[];
  auftraege: Auftrag[];
  zustand: Record<string, unknown> | null;
  risiko: {
    fassung: string | null;
    parameter: Record<string, unknown>;
    kaufsperre_grund: string;
    notaus_grund: string;
    orderfehler_in_folge: Zahl;
    lauf_id: string;
  } | null;
}

// ---- Seite Studien ----
export interface StudienLauf {
  lauf_id: string;
  zeit: string;
  studie: string | null;
  kennzahlen: Record<string, Zahl>;
  haupt: string;
  bericht_datei: string | null;
  bericht: string | null;
}
export interface Studie {
  studie: string;
  datum: string;
  lauf_id: string | null;
  urteil: string;
  kern: string;
  notiz: string;
  haupt?: string;   // nur wenn die Hauptzahl des zaehlenden Laufs in die Irre fuehrt (z. B. Fonds)
  pr?: string;
  lauf: StudienLauf | null;
  weitere: StudienLauf[];
}
export interface Studien {
  stand: string;
  urteile: Record<string, string>;
  studien: Studie[];
  laufzettel_da: boolean;
}

// ---- Seite Ideen ----
export interface Ideen {
  da: boolean;
  geaendert?: string;
  abschnitte: { titel: string; text: string }[];
}

export interface ArgosDaten {
  erzeugt: string;
  lokal_aufgefrischt?: string;
  demo: boolean;
  abschnitte: {
    heute?: Abschnitt<Heute>;
    kern?: Abschnitt<Kern>;
    paper?: Abschnitt<Paper>;
    studien?: Abschnitt<Studien>;
    ideen?: Abschnitt<Ideen>;
  };
}
