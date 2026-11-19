// Seite "Gold-Signale": Lagebild heute + jedes Signal (21-30) mit Standard-Parametern.
import { useState } from "react";
import { prozent, zahl } from "../format";
import { FARBEN, Karte, LESEHILFE_KENNZAHLEN, MitDaten, ZeitDiagramm } from "../teile";
import type { ArgosDaten } from "../typen";

export function Signale(props: { daten: ArgosDaten }) {
  const [aus, setAus] = useState<Record<string, boolean>>({});
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.signale}>
        {(s) => {
          const alle = Object.keys(s.kurve[0] ?? {}).filter((k) => k !== "datum");
          const sichtbar = alle.filter((n) => !aus[n]);
          return (
            <>
              <Karte titel="Lagebild am letzten Tag" hinweis="Zum Anschauen, keine Handelsempfehlung.">
                <table>
                  <tbody>
                    {Object.entries(s.lagebild).map(([k, w]) => (
                      <tr key={k}><td>{k}</td><td><strong>{String(w ?? "–")}</strong></td></tr>
                    ))}
                  </tbody>
                </table>
              </Karte>
              <Karte titel="Goldkurs (GLD)" hinweis={`Ab ${s.holdout_ab} beginnt der Holdout. Den sehen die Signal-Kurven nicht.`}>
                <ZeitDiagramm daten={s.gold} linien={["GLD"]} hoehe={260} />
              </Karte>
              <Karte titel="Jedes Signal gegen 'Gold halten' (Wert von 1 €)" breit
                     hinweis={`Nur Entwicklungsdaten bis vor ${s.holdout_ab}, mit Kosten. Klick auf einen Namen blendet die Linie ein oder aus.`}>
                <div className="schalter">
                  {alle.map((n, i) => (
                    <button key={n} className={aus[n] ? "aus" : ""} onClick={() => setAus({ ...aus, [n]: !aus[n] })}>
                      <span className="punkt" style={{ background: FARBEN[i % FARBEN.length] }} />{n}
                    </button>
                  ))}
                </div>
                <ZeitDiagramm daten={s.kurve} linien={sichtbar} hoehe={360}
                              farbeVon={(n) => FARBEN[alle.indexOf(n) % FARBEN.length]} />
              </Karte>
              <Karte titel="Kennzahlen je Signal" breit
                     hinweis="Das ist KEIN Urteil. Ob ein Signal wirklich etwas taugt, prüft signale_validieren.py (Walk-Forward, Zufallstest, Deflated Sharpe). Den Bericht findest du unter 'Berichte'.">
                <table>
                  <thead>
                    <tr><th>Signal</th><th>Parameter</th><th>investiert</th><th>Trades</th><th>CAGR</th><th>Sharpe</th><th>Max. DD</th></tr>
                  </thead>
                  <tbody>
                    {s.tabelle.map((z) => z.fehler ? (
                      <tr key={z.signal}><td>{z.signal}</td><td colSpan={6} className="schlecht-text">{z.fehler}</td></tr>
                    ) : (
                      <tr key={z.signal}>
                        <td>{z.signal}</td><td><code>{z.parameter}</code></td>
                        <td>{prozent(z.investiert, 0)}</td><td>{z.trades}</td>
                        <td>{prozent(z.CAGR)}</td><td>{zahl(z.Sharpe)}</td><td>{prozent(z.MaxDD)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="hinweis">{LESEHILFE_KENNZAHLEN}</p>
              </Karte>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
