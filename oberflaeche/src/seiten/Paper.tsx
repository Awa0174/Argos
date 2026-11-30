// Seite "Paper & Risiko": Demokonto, Auftraege und Risiko-Schicht.
// Liest nur die Dateien von paper_trading_mt5.py (verbindet NICHT mit MT5). Order- und Kontonummern kommen nicht vor.
import { prozent, zahl, zeitpunkt } from "../format";
import { Kachel, Karte, MitDaten, ZeitDiagramm } from "../teile";
import type { ArgosDaten } from "../typen";

// Einstellungen der Risiko-Schicht in Worten. Unbekannte Namen erscheinen so, wie sie heissen.
const PARAMETER: Record<string, string> = {
  sperre_nach_stop_tage: "Tage Pause für einen Markt nach einem Stop",
  stop_nachziehen: "Stop wird nachgezogen",
  stop_risiko_ab_kauf: "Stop-Abstand gilt ab dem Kaufkurs",
};
const ZUSTAND: Record<string, string> = {
  hoechststand: "Höchster Kontostand bisher",
  letzter_kontostand: "Letzter Kontostand",
  letztes_datum: "Stand vom",
  dd_gesperrt: "Gesperrt wegen zu großem Rückgang",
  orderfehler_in_folge: "Orderfehler in Folge",
  tagesverlust_sperre_bis: "Tagesverlust-Sperre bis",
  offen: "Offene Positionen",
  ausgestoppt: "Ausgestoppte Märkte",
  gestoppt_am: "Gestoppt am",
};

function wert(x: unknown): string {
  if (x === null || x === undefined || x === "") return "–";
  if (typeof x === "boolean") return x ? "ja" : "nein";
  if (typeof x === "number") return Number.isInteger(x) ? x.toLocaleString("de-DE") : zahl(x);
  if (Array.isArray(x)) return x.length ? x.map((v) => (typeof v === "object" ? JSON.stringify(v) : String(v))).join(", ") : "keine";
  if (typeof x === "object") {
    const e = Object.entries(x as Record<string, unknown>);
    return e.length ? e.map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(", ") : "keine";
  }
  return String(x);
}

export function Paper(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.paper}>
        {(p) => {
          const letzter = p.konto[p.konto.length - 1];
          const erster = p.konto[0];
          return (
            <>
              {p.notaus && (
                <div className="fehlerbox breit"><strong>NOTAUS.txt liegt im Ordner:</strong> Paper Trading sendet nichts mehr an den Broker, auch kein Schließen und keinen Stop. {p.risiko?.notaus_grund}</div>
              )}
              {p.kaufsperre && (
                <div className="fehlerbox breit"><strong>KAUFSPERRE.txt liegt im Ordner:</strong> Paper Trading kauft nichts Neues. Schließen und Stops gehen weiter. {p.risiko?.kaufsperre_grund}</div>
              )}
              <Karte titel="Demokonto über die Zeit" breit hinweis="Ein Punkt pro Abendlauf (paper_konto.csv). Spielgeld auf dem MetaQuotes-Demokonto.">
                {p.konto.length === 0 ? (
                  <p>Noch keine Daten. Die Kurve entsteht, sobald der Abendlauf ein paar Tage gelaufen ist.</p>
                ) : (
                  <>
                    <div className="kacheln">
                      <Kachel name="Konto heute" wert={zahl(letzter.Equity as number)} />
                      <Kachel name="seit Start" wert={prozent(((letzter.Equity as number) / (erster.Equity as number)) - 1, 2)} />
                      <Kachel name="Rückgang vom Höchststand" wert={prozent(letzter.Drawdown as number, 2)} />
                      <Kachel name="Tage" wert={String(p.konto.length)} />
                    </div>
                    <ZeitDiagramm daten={p.konto} linien={["Equity"]} format={(x) => zahl(x)} hoehe={260} />
                  </>
                )}
              </Karte>

              <Karte titel="Risiko-Schicht" hinweis={p.risiko ? `Einstellungen im letzten Abendlauf (${p.risiko.lauf_id}).` : undefined}>
                {!p.risiko ? <p>Noch kein Abendbericht.</p> : (
                  <table>
                    <tbody>
                      <tr><td>Fassung</td><td><strong>{p.risiko.fassung ?? "–"}</strong></td></tr>
                      {Object.entries(p.risiko.parameter).map(([k, v]) => (
                        <tr key={k}><td>{PARAMETER[k] ?? k}</td><td>{wert(v)}</td></tr>
                      ))}
                      <tr><td>Orderfehler in Folge</td><td>{wert(p.risiko.orderfehler_in_folge)}</td></tr>
                      <tr><td>Notbremse (NOTAUS.txt)</td><td className={p.notaus ? "schlecht-text" : ""}>{p.notaus ? "AN" : "aus"}</td></tr>
                      <tr><td>Kaufsperre (KAUFSPERRE.txt)</td><td className={p.kaufsperre ? "schlecht-text" : ""}>{p.kaufsperre ? "AN" : "aus"}</td></tr>
                    </tbody>
                  </table>
                )}
              </Karte>

              <Karte titel="Zustand zwischen den Tagen" hinweis="Aus paper_zustand.json. Das merkt sich Paper Trading von einem Abend zum nächsten.">
                {!p.zustand ? <p>Noch kein Zustand gespeichert.</p> : (
                  <table>
                    <tbody>
                      {Object.entries(p.zustand).map(([k, v]) => (
                        <tr key={k}><td>{ZUSTAND[k] ?? k}</td><td>{wert(v)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Karte>

              <Karte titel="Aufträge an den Broker" breit hinweis="Aus paper_auftraege.jsonl, neueste oben. Abgleich = hat Argos danach nachgesehen, ob es wirklich so beim Broker steht.">
                {p.auftraege.length === 0 ? <p>Noch keine Aufträge.</p> : (
                  <div className="scroll">
                    <table>
                      <thead><tr><th>Zeit</th><th>Markt</th><th>Aktion</th><th>Menge</th><th>Kurs</th><th>Stop</th><th>Grund</th><th>Broker</th><th>Abgleich</th></tr></thead>
                      <tbody>
                        {p.auftraege.map((a) => (
                          <tr key={a.auftrag_id}>
                            <td>{zeitpunkt(a.zeit)}</td>
                            <td>{a.symbol}</td>
                            <td>{a.aktion}</td>
                            <td>{wert(a.menge)}</td>
                            <td>{wert(a.kurs)}</td>
                            <td>{wert(a.stop)}</td>
                            <td className="leise">{a.grund}</td>
                            <td className={a.klasse === "ausgefuehrt" ? "gut-text" : "schlecht-text"}>
                              {a.klasse ?? "keine Antwort"}{a.text ? `: ${a.text}` : ""}
                            </td>
                            <td>{a.abgleich ?? "–"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Karte>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
