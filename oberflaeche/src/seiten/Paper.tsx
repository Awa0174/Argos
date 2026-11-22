// Seite "Paper Trading": liest nur die Dateien von paper_trading_mt5.py (verbindet NICHT mit MT5).
import { geld, prozent } from "../format";
import { Kachel, Karte, MitDaten, ZeitDiagramm } from "../teile";
import type { ArgosDaten } from "../typen";

export function Paper(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.paper}>
        {(p) => {
          const letzter = p.konto[p.konto.length - 1];
          const erster = p.konto[0];
          const spalten = p.protokoll.length ? Object.keys(p.protokoll[0]) : [];
          return (
            <>
              {p.notaus && (
                <div className="fehlerbox breit"><strong>NOTAUS.txt liegt im Ordner:</strong> Paper Trading sendet nichts mehr an den Broker, auch kein Schließen und keinen Stop.</div>
              )}
              {!p.notaus && p.kaufsperre && (
                <div className="fehlerbox breit"><strong>KAUFSPERRE.txt liegt im Ordner:</strong> Paper Trading kauft nichts Neues. Schließen und Stops gehen weiter. Den Grund nennt die Datei und der Abendbericht.</div>
              )}
              {p.notaus && p.kaufsperre && (
                <div className="fehlerbox breit"><strong>Außerdem liegt KAUFSPERRE.txt im Ordner:</strong> Sie bleibt, wenn du NOTAUS.txt löschst. Dann wird weiter nichts Neues gekauft, Schließen und Stops gehen wieder.</div>
              )}
              <Karte titel="Demokonto über die Zeit" breit
                     hinweis="Ein Punkt pro Tageslauf von paper_trading_mt5.py --handeln.">
                {p.konto.length === 0 ? (
                  <p>Noch keine Daten. Die Kurve entsteht, sobald <code>python paper_trading_mt5.py --handeln</code> ein paar Tage gelaufen ist (Datei <code>paper_konto.csv</code>).</p>
                ) : (
                  <>
                    <div className="kacheln">
                      <Kachel name="Equity heute" wert={geld(letzter.Equity as number)} />
                      <Kachel name="seit Start" wert={prozent(((letzter.Equity as number) / (erster.Equity as number)) - 1)} />
                      <Kachel name="Drawdown jetzt" wert={prozent(letzter.Drawdown as number)} />
                      <Kachel name="Tage" wert={String(p.konto.length)} />
                    </div>
                    <ZeitDiagramm daten={p.konto} linien={["Equity"]} format={geld} hoehe={280} />
                  </>
                )}
              </Karte>
              <Karte titel="Letzte Aktionen" breit hinweis="Aus paper_protokoll.csv, neueste unten.">
                {p.protokoll.length === 0 ? <p>Noch keine Aktionen protokolliert.</p> : (
                  <div className="scroll">
                    <table>
                      <thead><tr>{spalten.map((s) => <th key={s}>{s}</th>)}</tr></thead>
                      <tbody>
                        {p.protokoll.map((z, i) => (
                          <tr key={i}>{spalten.map((s) => <td key={s}>{String(z[s] ?? "")}</td>)}</tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Karte>
              {p.zustand && (
                <Karte titel="Zustand zwischen den Tagen" hinweis="Aus paper_zustand.json.">
                  <pre className="protokoll">{JSON.stringify(p.zustand, null, 2)}</pre>
                </Karte>
              )}
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
