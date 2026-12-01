// Seite "Paper & Risiko": Demokonto, Auftraege und Risiko-Schicht.
// Liest nur die Dateien von paper_trading_mt5.py (verbindet NICHT mit MT5). Order- und Kontonummern kommen nicht vor.
import { prozent, zahl, zeitpunkt } from "../format";
import { Begriff, Kachel, Karte, Lesehilfe, MitDaten, Seitenkopf, ZeitDiagramm } from "../teile";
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
      <Seitenkopf icon="paper" titel="Paper & Risiko" kicker="Demokonto · Aufträge · Sicherungen">
        Das Übungskonto mit Spielgeld: wie es sich entwickelt, welche Aufträge an den Broker gingen und welche
        Sicherungen eingestellt sind.
      </Seitenkopf>
      <MitDaten abschnitt={props.daten.abschnitte.paper}>
        {(p) => {
          const letzter = p.konto[p.konto.length - 1];
          const erster = p.konto[0];
          return (
            <>
              {p.notaus && (
                <div className="fehlerbox breit"><strong>Die Notbremse ist an (NOTAUS.txt):</strong> Argos sendet nichts mehr an den Broker, auch kein Verkaufen und keinen Stop. {p.risiko?.notaus_grund}</div>
              )}
              {p.kaufsperre && (
                <div className="fehlerbox breit"><strong>Die Kaufsperre ist an (KAUFSPERRE.txt):</strong> Argos kauft nichts Neues. Verkaufen und Stops gehen weiter. {p.risiko?.kaufsperre_grund}</div>
              )}
              <Karte titel="Demokonto über die Zeit" icon="konto" breit hinweis="Ein Punkt pro Abendlauf. Spielgeld auf dem MetaQuotes-Demokonto, kein echtes Geld.">
                {p.konto.length === 0 ? (
                  <p>Noch keine Daten. Die Kurve entsteht, sobald der Abendlauf ein paar Tage gelaufen ist.</p>
                ) : (
                  <>
                    <div className="kacheln">
                      <Kachel name="Konto heute" wert={zahl(letzter.Equity as number)} />
                      <Kachel name="seit Start" wert={prozent(((letzter.Equity as number) / (erster.Equity as number)) - 1, 2)} />
                      <Kachel name="Rückgang vom Höchststand" wert={prozent(letzter.Drawdown as number, 2)} />
                      <Kachel name="Abendläufe" wert={String(p.konto.length)} />
                    </div>
                    <ZeitDiagramm daten={p.konto} linien={["Equity"]} format={(x) => zahl(x)} hoehe={240} />
                  </>
                )}
              </Karte>

              <Karte titel="Sicherungen (Risiko-Schicht)" icon="schild"
                     hinweis={p.risiko ? `So war die Risiko-Schicht im letzten Abendlauf eingestellt.` : undefined}>
                {!p.risiko ? <p>Noch kein Abendbericht.</p> : (
                  <table>
                    <tbody>
                      <tr><td>Fassung</td><td><span className="marke akzent">{p.risiko.fassung ?? "–"}</span></td></tr>
                      {Object.entries(p.risiko.parameter).map(([k, v]) => (
                        <tr key={k}><td>{PARAMETER[k] ?? k}</td><td>{wert(v)}</td></tr>
                      ))}
                      <tr><td>Orderfehler in Folge</td><td>{wert(p.risiko.orderfehler_in_folge)}</td></tr>
                      <tr><td><Begriff wort="notaus">Notbremse</Begriff></td><td><span className={`marke ${p.notaus ? "schlecht" : "gut"}`}>{p.notaus ? "AN" : "aus"}</span></td></tr>
                      <tr><td><Begriff wort="kaufsperre">Kaufsperre</Begriff></td><td><span className={`marke ${p.kaufsperre ? "schlecht" : "gut"}`}>{p.kaufsperre ? "AN" : "aus"}</span></td></tr>
                    </tbody>
                  </table>
                )}
              </Karte>

              <Karte titel="Aufträge an den Broker" icon="paper" hinweis="Neueste oben. Bisher waren es nur Probeaufträge, um die Technik zu testen.">
                {p.auftraege.length === 0 ? <p>Noch keine Aufträge.</p> : (
                  <ul className="regel-liste">
                    {p.auftraege.map((a) => (
                      <li key={a.auftrag_id} title={a.grund}>
                        <span className="regel-name">
                          {a.aktion} {a.symbol}
                          <div className="leise">{zeitpunkt(a.zeit)} · Menge {wert(a.menge)}{a.kurs ? ` · Kurs ${wert(a.kurs)}` : ""}</div>
                        </span>
                        <span className={`marke ${a.klasse === "ausgefuehrt" ? "gut" : "schlecht"}`}
                              title={a.text || a.kommentar || ""}>
                          {a.klasse === "ausgefuehrt" ? "ausgeführt" : a.klasse ?? "keine Antwort"}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Karte>

              <section className="karte breit">
                <details>
                  <summary><strong>Technische Details</strong> <span className="leise">(was sich Argos zwischen den Abenden merkt, alle Auftragsfelder)</span></summary>
                  {p.zustand && (
                    <table>
                      <tbody>
                        {Object.entries(p.zustand).map(([k, v]) => (
                          <tr key={k}><td>{ZUSTAND[k] ?? k}</td><td>{wert(v)}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                  {p.auftraege.length > 0 && (
                    <div className="scroll abstand">
                      <table>
                        <thead><tr><th>Zeit</th><th>Markt</th><th>Aktion</th><th>Menge</th><th>Kurs</th><th><Begriff wort="stop">Stop</Begriff></th><th>Grund</th><th>Broker</th><th><Begriff wort="abgleich">Abgleich</Begriff></th></tr></thead>
                        <tbody>
                          {p.auftraege.map((a) => (
                            <tr key={a.auftrag_id}>
                              <td>{zeitpunkt(a.zeit)}</td><td>{a.symbol}</td><td>{a.aktion}</td><td>{wert(a.menge)}</td>
                              <td>{wert(a.kurs)}</td><td>{wert(a.stop)}</td><td className="leise">{a.grund}</td>
                              <td>{a.klasse ?? "–"}{a.text ? `: ${a.text}` : ""}</td><td>{a.abgleich ?? "–"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </details>
              </section>

              <Lesehilfe>
                <ul>
                  <li>Das Konto ist ein <strong>Demokonto</strong> mit Spielgeld. Es geht kein echtes Geld verloren.</li>
                  <li>Argos handelt nur mit Regeln, die ihren Test bestanden haben. Bisher hat keine bestanden, darum bewegt sich das Konto kaum.</li>
                  <li>Die <strong>Sicherungen</strong> begrenzen Verluste: Jeder Kauf bekommt einen <Begriff wort="stop">Stop</Begriff>, und nach einem Stop macht der Markt eine Pause.</li>
                  <li>Notbremse und Kaufsperre schaltest nur du ab, indem du die Datei im Ordner löschst. Die Seite hat dafür absichtlich keinen Knopf.</li>
                </ul>
              </Lesehilfe>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
