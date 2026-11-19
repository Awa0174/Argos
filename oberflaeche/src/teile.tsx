// Wiederverwendbare Bausteine fuer alle Seiten: Karte, Kennzahl-Kachel, Liniendiagramm, Tabelle.
import type { ReactNode } from "react";
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { datumKurz, prozent, zahl } from "./format";
import type { Abschnitt, Kennzahlen, KurvenPunkt } from "./typen";

// Feste Farben je Linie (in der Reihenfolge der Linien). In stil.css stehen dieselben Farben.
export const FARBEN = ["#2f6fdb", "#e0863a", "#2a9d6f", "#c0457a", "#8a63d2", "#b59a1c", "#3aa6c9", "#7a7f87"];

export function Karte(props: { titel: string; hinweis?: string; children: ReactNode; breit?: boolean }) {
  return (
    <section className={"karte" + (props.breit ? " breit" : "")}>
      <h3>{props.titel}</h3>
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

/** Tabelle CAGR / Vola / Sharpe / MaxDD fuer mehrere Strategien nebeneinander. */
export function KennzahlenTabelle(props: { kennzahlen: Record<string, Kennzahlen> }) {
  const namen = Object.keys(props.kennzahlen);
  return (
    <table>
      <thead>
        <tr><th></th><th>CAGR</th><th>Vola</th><th>Sharpe</th><th>Max. Drawdown</th></tr>
      </thead>
      <tbody>
        {namen.map((n, i) => {
          const k = props.kennzahlen[n];
          return (
            <tr key={n}>
              <td><span className="punkt" style={{ background: FARBEN[i % FARBEN.length] }} />{n}</td>
              <td>{prozent(k.CAGR)}</td>
              <td>{prozent(k.Vola)}</td>
              <td>{zahl(k.Sharpe)}</td>
              <td>{prozent(k.MaxDD)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export const LESEHILFE_KENNZAHLEN =
  "CAGR = durchschnittlicher Gewinn pro Jahr. Vola = wie stark es schwankt. " +
  "Sharpe = Gewinn pro Schwankung (ueber 0,5 ordentlich, ueber 1 sehr gut). " +
  "Max. Drawdown = groesster Absturz vom Hoechststand.";
