// Seite "Validierung": ist der SMA-Vorteil echt oder Zufall? (Punkte 11-16, 19)
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { prozent, zahl } from "../format";
import { FARBEN, Kachel, Karte, MitDaten, ZeitDiagramm } from "../teile";
import type { ArgosDaten } from "../typen";

export function Validierung(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.validierung}>
        {(v) => {
          const bestanden = v.pruefungen.filter((p) => p.ok).length;
          const hist = v.histogramm.map((h) => ({ ...h, mitte: zahl(((h.von ?? 0) + (h.bis ?? 0)) / 2) }));
          const linien = Object.keys(v.kurve[0] ?? {}).filter((k) => k !== "datum");
          return (
            <>
              <Karte titel="Gesamturteil" hinweis={`SMA-Regel für ${v.werte.join(", ")}. Entwicklung ${v.entwicklung}, Holdout ab ${v.holdout_ab} bleibt zu.`}>
                <div className="kacheln">
                  <Kachel name="Bestanden" wert={`${bestanden} / ${v.pruefungen.length}`}
                          gut={bestanden === v.pruefungen.length} />
                  <Kachel name="Walk-Forward-Effizienz" wert={zahl(v.effizienz)} gut={(v.effizienz ?? 0) >= 0.5}
                          klein="über 0,5 gut" />
                  <Kachel name="Parameter stabil" wert={v.parameter_stabil ? "ja" : "nein"} gut={v.parameter_stabil} />
                </div>
                <ul className="pruefliste">
                  {v.pruefungen.map((p) => (
                    <li key={p.name} className={p.ok ? "gut-text" : "schlecht-text"}>
                      {p.ok ? "✓" : "✗"} {p.name}
                    </li>
                  ))}
                </ul>
              </Karte>
              <Karte titel="Walk-Forward: nur ehrliche Testjahre aneinandergehängt"
                     hinweis="Jedes Jahr wurde mit Parametern gehandelt, die nur aus den 4 Jahren davor gewählt wurden.">
                <ZeitDiagramm daten={v.kurve} linien={linien} hoehe={300} />
              </Karte>
              <Karte titel="Walk-Forward-Fenster" breit
                     hinweis="Sharpe im Training gegen Sharpe im Test. Fällt der Test stark ab, ist die Regel überangepasst.">
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={v.walk_forward.map((w) => ({ ...w, jahr: w.Test.slice(0, 7) }))}>
                    <CartesianGrid stroke="var(--linie)" vertical={false} />
                    <XAxis dataKey="jahr" stroke="var(--text-leise)" fontSize={12} />
                    <YAxis stroke="var(--text-leise)" fontSize={12} />
                    <Tooltip formatter={(x: number) => zahl(x)}
                             contentStyle={{ background: "var(--flaeche)", border: "1px solid var(--linie)" }} />
                    <Bar isAnimationActive={false} dataKey="Sharpe_Training" name="Sharpe Training" fill={FARBEN[7]} />
                    <Bar isAnimationActive={false} dataKey="Sharpe_Test" name="Sharpe Test" fill={FARBEN[0]} />
                  </BarChart>
                </ResponsiveContainer>
                <table>
                  <thead><tr><th>Training</th><th>Test</th><th>gewählt</th><th>Sharpe Training</th><th>Sharpe Test</th></tr></thead>
                  <tbody>
                    {v.walk_forward.map((w) => (
                      <tr key={w.Test}><td>{w.Training}</td><td>{w.Test}</td><td><code>{w.bester_Param}</code></td>
                        <td>{zahl(w.Sharpe_Training)}</td><td>{zahl(w.Sharpe_Test)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </Karte>
              <Karte titel="Monte-Carlo: 2000 mögliche 10-Jahres-Verläufe"
                     hinweis="Wohin 1 € nach 10 Jahren kommt. Balken links von 1 = Verlust.">
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={hist} barCategoryGap={1}>
                    <CartesianGrid stroke="var(--linie)" vertical={false} />
                    <XAxis dataKey="mitte" stroke="var(--text-leise)" fontSize={12} />
                    <YAxis stroke="var(--text-leise)" fontSize={12} />
                    <Tooltip contentStyle={{ background: "var(--flaeche)", border: "1px solid var(--linie)" }} />
                    <Bar isAnimationActive={false} dataKey="anzahl" name="Verläufe" fill={FARBEN[2]} />
                  </BarChart>
                </ResponsiveContainer>
                <table>
                  <tbody>
                    {Object.entries(v.monte_carlo).map(([k, w]) => (
                      <tr key={k}><td>{k}</td><td>{prozent(w)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </Karte>
              <Karte titel="Kosten-Stresstest" hinweis="Überlebt die Regel höhere Kosten?">
                <table>
                  <thead><tr><th></th><th>CAGR</th><th>Sharpe</th><th>Max. DD</th></tr></thead>
                  <tbody>
                    {v.kosten_stress.map((k) => (
                      <tr key={k.stufe}><td>{k.stufe}</td><td>{prozent(k.CAGR)}</td><td>{zahl(k.Sharpe)}</td><td>{prozent(k.MaxDD)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </Karte>
              <Karte titel="Echter Vorteil oder Zufall?" hinweis="p unter 0,05 = so ein Ergebnis wäre durch reinen Zufall selten.">
                <table>
                  <tbody>
                    {v.signifikanz.map((s) => (
                      <tr key={s.test}>
                        <td>{s.test}</td><td>p = {zahl(s.p, 3)}</td>
                        <td className={s.signifikant ? "gut-text" : "schlecht-text"}>{s.signifikant ? "ja" : "nein"}</td>
                        <td className="leise">{s.beschreibung}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Karte>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
