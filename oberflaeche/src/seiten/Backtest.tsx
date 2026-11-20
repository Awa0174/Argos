// Seite "Backtest": erster_backtest.py (SMA 200) und backtest_mit_risiko.py nebeneinander.
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { geld, prozent, zahl } from "../format";
import { FARBEN, Kachel, Karte, KennzahlenTabelle, LESEHILFE_KENNZAHLEN, MitDaten, ZeitDiagramm } from "../teile";
import type { ArgosDaten } from "../typen";

export function Backtest(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.backtest}>
        {(b) => (
          <>
            <Karte titel={`Erster Backtest: ${b.ticker}, SMA ${b.sma_tage} gegen Kaufen und Halten`} breit
                   hinweis={`Wert von 1 € über die Zeit (logarithmisch). ${b.von} bis ${b.bis}, ${b.trades} Wechsel.`
                     + (b.holdout_ab ? ` Ab ${b.holdout_ab} beginnt der Holdout. Er bleibt zu, bis die Schlussprüfung ihn einmal öffnet.` : "")}>
              <ZeitDiagramm daten={b.kurve} linien={Object.keys(b.kennzahlen)} log hoehe={340} />
              <KennzahlenTabelle kennzahlen={b.kennzahlen} />
              <p className="hinweis">{LESEHILFE_KENNZAHLEN}</p>
            </Karte>
            <Karte titel={`Kurs und ${b.sma_tage}-Tage-Durchschnitt`}
                   hinweis="Über der orangen Linie ist die Regel investiert, darunter in Cash.">
              <ZeitDiagramm daten={b.kurs} linien={["Kurs", "SMA"]} hoehe={260} />
            </Karte>
          </>
        )}
      </MitDaten>
      <MitDaten abschnitt={props.daten.abschnitte.risiko}>
        {(r) => {
          const linien = Object.keys(r.kennzahlen);
          const ende = r.kurve[r.kurve.length - 1];
          const eingriffe = r.eingriffe.filter((e) => e.anzahl > 0);
          return (
            <>
              <Karte titel="Mit Risiko-Schicht: Kontoverlauf" breit
                     hinweis={`${Object.keys(r.werte).join(", ")} · Start ${geld(r.start_kapital)} · ${r.von} bis ${r.bis} · ${r.trades ?? "?"} Trades`
                       + (r.holdout_ab ? ` · Holdout ab ${r.holdout_ab} bleibt zu` : "")}>
                <div className="kacheln">
                  <Kachel name="Endkapital" wert={geld(ende?.[linien[0]] as number)} />
                  <Kachel name="CAGR" wert={prozent(r.kennzahlen[linien[0]].CAGR)} />
                  <Kachel name="Max. Drawdown" wert={prozent(r.kennzahlen[linien[0]].MaxDD)}
                          gut={(r.kennzahlen[linien[0]].MaxDD ?? -1) > -0.2} />
                  <Kachel name="Sharpe" wert={zahl(r.kennzahlen[linien[0]].Sharpe)} />
                </div>
                <ZeitDiagramm daten={r.kurve} linien={linien} format={geld} hoehe={300} />
                <KennzahlenTabelle kennzahlen={r.kennzahlen} />
              </Karte>
              <Karte titel="Drawdown: wie tief unter dem Hoechststand?"
                     hinweis="Bei −20 % sperrt die Risiko-Schicht neue Trades (dd_sperre).">
                <ZeitDiagramm daten={r.drawdown} linien={linien} format={(x) => prozent(x, 0)} hoehe={240} />
              </Karte>
              <Karte titel="Was die Risiko-Schicht getan hat" hinweis="Wie oft jede Regel eingegriffen hat.">
                {eingriffe.length === 0 ? <p>Keine Eingriffe.</p> : (
                  <ResponsiveContainer width="100%" height={Math.max(120, eingriffe.length * 34)}>
                    <BarChart data={eingriffe} layout="vertical" margin={{ left: 24, right: 16 }}>
                      <CartesianGrid stroke="var(--linie)" horizontal={false} />
                      <XAxis type="number" stroke="var(--text-leise)" fontSize={12} allowDecimals={false} />
                      <YAxis type="category" dataKey="art" width={150} stroke="var(--text-leise)" fontSize={12} />
                      <Tooltip contentStyle={{ background: "var(--flaeche)", border: "1px solid var(--linie)" }} />
                      <Bar isAnimationActive={false} dataKey="anzahl" fill={FARBEN[0]} radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </Karte>
              <Karte titel="Letzte Einträge im Risiko-Protokoll">
                <pre className="protokoll">{r.protokoll_ende.join("\n")}</pre>
              </Karte>
              <Karte titel="Einstellungen der Risiko-Schicht" hinweis="Aus RisikoEinstellungen in risiko.py.">
                <table>
                  <tbody>
                    {Object.entries(r.einstellungen).map(([k, w]) => (
                      <tr key={k}><td><code>{k}</code></td><td>{String(w)}</td></tr>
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
