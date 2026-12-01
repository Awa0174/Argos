// Wiederverwendbare Bausteine fuer alle Seiten: Karte, Kennzahl-Kachel, Liniendiagramm, Tabelle.
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { datumKurz, zahl } from "./format";
import type { Abschnitt, KurvenPunkt } from "./typen";

// Feste Farben je Linie (in der Reihenfolge der Linien). In stil.css stehen dieselben Farben.
export const FARBEN = ["var(--akzent)", "#e0863a", "#2a9d6f", "#c0457a", "#8a63d2", "#b59a1c", "#3aa6c9", "#7a7f87"];

export function Karte(props: { titel: ReactNode; hinweis?: ReactNode; children: ReactNode; breit?: boolean; icon?: IconName }) {
  return (
    <section className={"karte" + (props.breit ? " breit" : "")}>
      <h3>{props.icon && <Icon name={props.icon} />}{props.titel}</h3>
      {props.hinweis && <p className="hinweis">{props.hinweis}</p>}
      {props.children}
    </section>
  );
}

export function Kachel(props: { name: string; wert: string; gut?: boolean | null; klein?: string }) {
  const klasse = props.gut === true ? "gut" : props.gut === false ? "schlecht" : "";
  return (
    <div className={"kachel " + klasse}>
      <div className="kachel-name">{props.name}</div>
      <div className="kachel-wert">{props.wert}</div>
      {props.klein && <div className="kachel-klein">{props.klein}</div>}
    </div>
  );
}

/** Zeigt den Fehler eines Abschnitts statt der Seite, falls Python dort gescheitert ist. */
export function MitDaten<T>(props: { abschnitt?: Abschnitt<T>; children: (d: T) => ReactNode }) {
  const a = props.abschnitt;
  if (!a) return <p className="hinweis">Dieser Abschnitt fehlt in daten.json.</p>;
  if (!a.ok) {
    return (
      <div className="fehlerbox">
        <strong>Hier ist beim Rechnen etwas schiefgegangen:</strong>
        <pre>{a.fehler}</pre>
        <details>
          <summary>Technische Details</summary>
          <pre>{a.details}</pre>
        </details>
      </div>
    );
  }
  return <>{props.children(a.daten)}</>;
}

/** Liniendiagramm ueber der Zeit. linien = welche Spalten der Kurve gezeichnet werden. */
export function ZeitDiagramm(props: {
  daten: KurvenPunkt[];
  linien: string[];
  hoehe?: number;
  format?: (x: number) => string;
  log?: boolean;
  farbeVon?: (name: string, i: number) => string; // feste Farbe je Linie (sonst nach Reihenfolge)
}) {
  const format = props.format ?? ((x: number) => zahl(x));
  return (
    <ResponsiveContainer width="100%" height={props.hoehe ?? 300}>
      <LineChart data={props.daten} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--linie)" vertical={false} />
        <XAxis dataKey="datum" tickFormatter={datumKurz} minTickGap={40} stroke="var(--text-leise)" fontSize={12} />
        <YAxis
          scale={props.log ? "log" : "auto"}
          domain={["auto", "auto"]}
          tickFormatter={format}
          width={64}
          stroke="var(--text-leise)"
          fontSize={12}
        />
        <Tooltip
          formatter={(w: number) => format(w)}
          contentStyle={{ background: "var(--flaeche)", border: "1px solid var(--linie)", borderRadius: 8 }}
        />
        <Legend wrapperStyle={{ fontSize: 13 }} />
        {props.linien.map((name, i) => (
          <Line key={name} type="monotone" dataKey={name} stroke={props.farbeVon ? props.farbeVon(name, i) : FARBEN[i % FARBEN.length]}
                dot={false} strokeWidth={i === 0 ? 2.2 : 1.6} isAnimationActive={false} connectNulls />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

// ---------------------------------------------------------------------------
// Kleine Symbole (selbst gezeichnet, 16 x 16). Neues Symbol: eine Zeile in PFADE ergaenzen.
// ---------------------------------------------------------------------------
const PFADE = {
  heute: "M2 8h3l2-5 2 10 2-5h3",                                        // Puls
  kern: "M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM8 4.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7ZM8 7.3v1.4", // Zielscheibe
  paper: "M2 4.5h12v8H2zM2 7h12M10.5 10h1.5",                             // Geldboerse/Karte
  studien: "M6 1.5h4M6.8 1.5v4.2L2.6 13a1 1 0 0 0 .9 1.5h9a1 1 0 0 0 .9-1.5L9.2 5.7V1.5M4.3 10h7.4", // Kolben
  ideen: "M6 12.5h4M6.5 14.5h3M8 1.5a4.5 4.5 0 0 0-2.7 8.1c.4.3.7.8.7 1.3v.6h4v-.6c0-.5.3-1 .7-1.3A4.5 4.5 0 0 0 8 1.5Z", // Gluehbirne
  ok: "M3 8.5l3 3 7-7",
  warnung: "M8 2 1.5 13.5h13L8 2ZM8 6.5v3M8 11.6v.1",
  stopp: "M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM5.5 5.5l5 5M10.5 5.5l-5 5",
  uhr: "M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM8 4.5V8l2.5 1.5",
  schild: "M8 1.5 2.5 3.5v4c0 3.3 2.3 5.8 5.5 7 3.2-1.2 5.5-3.7 5.5-7v-4L8 1.5Z",
  konto: "M1.5 13.5h13M3 13.5V8M6.3 13.5V5M9.6 13.5V9M13 13.5V3",
  info: "M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM8 7v4.5M8 4.6v.1",
  sonne: "M8 5a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM8 1v1.5M8 13.5V15M1 8h1.5M13.5 8H15M3 3l1 1M12 12l1 1M3 13l1-1M12 4l1-1",
  mond: "M13.5 9.5A5.5 5.5 0 0 1 6.5 2.5a5.5 5.5 0 1 0 7 7Z",
  auge: "M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8ZM8 6a2 2 0 1 0 0 4 2 2 0 0 0 0-4Z",
  rechts: "M6 3.5 10.5 8 6 12.5",
} as const;
export type IconName = keyof typeof PFADE;

export function Icon(props: { name: IconName }) {
  return <svg className="icon" viewBox="0 0 16 16" aria-hidden><path d={PFADE[props.name]} /></svg>;
}

/** Ueberschrift einer Seite: Titel und ein Satz, worum es geht. */
export function Seitenkopf(props: { icon: IconName; titel: string; kicker?: string; children: ReactNode }) {
  return (
    <div className="seitenkopf breit">
      {props.kicker && <div className="mono">{props.kicker}</div>}
      <h1><mark className="hl">{props.titel}</mark></h1>
      <p>{props.children}</p>
    </div>
  );
}

/** Aufklappbarer Kasten "So liest du diese Seite". */
export function Lesehilfe(props: { children: ReactNode }) {
  return (
    <details className="lesehilfe breit">
      <summary><Icon name="info" />So liest du diese Seite</summary>
      {props.children}
    </details>
  );
}

/** Status mit rundem Symbol: Ton gut / gelb / schlecht / neutral. */
export function Status(props: { ton: "gut" | "gelb" | "schlecht" | "neutral"; icon: IconName; titel: string; wert: ReactNode; klein?: ReactNode }) {
  return (
    <div className={`status ton-${props.ton}`}>
      <div className="status-symbol"><Icon name={props.icon} /></div>
      <div>
        <div className="status-titel">{props.titel}</div>
        <div className="status-wert">{props.wert}</div>
        {props.klein && <div className="status-klein">{props.klein}</div>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Woerterbuch: schwierige Woerter mit einer Erklaerung zum Antippen.
// Neues Wort: hier eine Zeile ergaenzen, dann <Begriff wort="...">Text</Begriff> benutzen.
// ---------------------------------------------------------------------------
export const BEGRIFFE = {
  sharpe: "Sharpe: Gewinn geteilt durch Schwankung, auf ein Jahr gerechnet. Je höher, desto mehr Gewinn pro Nervenkitzel. Über 0,5 ist ordentlich, über 1 sehr gut.",
  p: "p-Wert: Wie wahrscheinlich ein so gutes Ergebnis wäre, wenn die Regel in Wahrheit nichts kann. Klein (unter 0,05) heißt: vermutlich kein Zufall.",
  holdout: "Holdout: Der letzte Teil der Daten bleibt verschlossen, bis die Regel fertig ist. Erst dann wird einmal darauf getestet. So kann man sich nicht selbst betrügen.",
  schatten: "Schattenbetrieb: Die Regel entscheidet jeden Abend, handelt aber nicht. Argos schreibt nur mit, was sie getan hätte.",
  drawdown: "Rückgang (Drawdown): Wie weit das Konto vom bisher höchsten Stand gefallen ist.",
  unsicherheit: "Unsicherheit: Der wahre Sharpe liegt mit etwa 95 % Sicherheit im Bereich Sharpe plus/minus diesem Wert. Am Anfang ist der Bereich riesig.",
  trendfilter: "Trendfilter: Liegt der Kurs unter seinem Durchschnitt der letzten 200 Tage, geht die Regel raus. Liegt er darüber, ist sie drin.",
  notaus: "Notbremse: Liegt die Datei NOTAUS.txt im Ordner, sendet Argos nichts mehr an den Broker. Nur du kannst sie löschen.",
  kaufsperre: "Kaufsperre: Liegt KAUFSPERRE.txt im Ordner, kauft Argos nichts Neues. Verkaufen und Stops gehen weiter.",
  stop: "Stop: Ein Verkaufsauftrag, der automatisch greift, wenn der Kurs unter eine Grenze fällt. Er begrenzt den Verlust.",
  abgleich: "Abgleich: Nach jedem Auftrag schaut Argos beim Broker nach, ob er wirklich so ausgeführt wurde.",
  uebung: "Übung: Die Regel darf mit Spielgeld handeln, obwohl sie ihren Test nicht bestanden hat. Nur zum Üben der Technik.",
} as const;

export function Begriff(props: { wort: keyof typeof BEGRIFFE; children: ReactNode }) {
  const [offen, setOffen] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!offen) return;
    const zu = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOffen(false); };
    document.addEventListener("click", zu);
    return () => document.removeEventListener("click", zu);
  }, [offen]);
  return (
    <span className="begriff-wrap" ref={ref}>
      <button type="button" className="begriff" onClick={() => setOffen(!offen)} aria-expanded={offen}>
        {props.children}
      </button>
      {offen && <span className="begriff-blase" role="tooltip">{BEGRIFFE[props.wort]}</span>}
    </span>
  );
}
