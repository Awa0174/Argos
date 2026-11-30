// Seite "Heute": die Startseite. Lief der Abendlauf? Ist etwas gesperrt? Was sagen die Regeln?
// Liest nur Dateien (abendberichte.jsonl, regeln_stimmen.csv). Verbindet NICHT mit MetaTrader.
import { tag, zahl, zeitpunkt } from "../format";
import { Kachel, Karte, MitDaten } from "../teile";
import type { ArgosDaten } from "../typen";

const AMPEL_TEXT = {
  gruen: "Alles in Ordnung",
  gelb: "Bitte ansehen",
  rot: "Achtung",
};

export function Heute(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.heute}>
        {(h) => {
          const l = h.lauf;
          const kern = h.schatten?.regeln.filter((r) => r.kern) ?? [];
          const andere = h.schatten?.regeln.filter((r) => !r.kern) ?? [];
          const andereInvestiert = andere.filter((r) => r.investiert).length;
          return (
            <>
              <section className={`ampel ampel-${h.ampel.farbe} breit`}>
                <div className="ampel-licht" aria-hidden />
                <div>
                  <div className="ampel-titel">{AMPEL_TEXT[h.ampel.farbe]}</div>
                  {h.ampel.gruende.length === 0 ? (
                    <div>Der letzte Abendlauf lief ohne Auffälligkeiten. Keine Notbremse, keine Kaufsperre.</div>
                  ) : (
                    <ul className="pruefliste">{h.ampel.gruende.map((g, i) => <li key={i}>{g}</li>)}</ul>
                  )}
                </div>
              </section>

              <Karte titel="Letzter Abendlauf" hinweis="Aus abendberichte.jsonl. Zeiten in der Uhrzeit dieses Rechners.">
                {!l ? <p>Noch kein Abendlauf. Er startet täglich um 23:30 über die Windows-Aufgabe „Argos taeglich“.</p> : (
                  <>
                    <div className="kacheln">
                      <Kachel name="Ende des Laufs" wert={zeitpunkt(l.zeit_ende)} klein={`Lauf ${l.lauf_id}`} />
                      <Kachel name={`Demokonto (${l.konto.waehrung ?? ""})`} wert={zahl(l.konto.equity)}
                              klein={l.positionen ? `${l.positionen} offene Position(en)` : "keine offene Position"} />
                    </div>
                    <table>
                      <thead><tr><th>Markt</th><th>letzte Kerze</th><th>Schluss</th><th>Ergebnis</th></tr></thead>
                      <tbody>
                        {l.symbole.map((s) => (
                          <tr key={s.symbol}>
                            <td>{s.symbol}</td>
                            <td>{tag(s.letzte_kerze)}</td>
                            <td>{zahl(s.schluss)}</td>
                            <td className="leise">{s.status?.split("->").pop()?.trim() ?? "–"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {l.auffaelligkeiten.length > 0 && (
                      <ul className="pruefliste">
                        {l.auffaelligkeiten.map((a, i) => (
                          <li key={i}><strong className={a.stufe === "ACHTUNG" ? "schlecht-text" : ""}>{a.stufe}</strong> {a.text}</li>
                        ))}
                      </ul>
                    )}
                  </>
                )}
              </Karte>

              <Karte titel="Was die Regeln heute sagen"
                     hinweis="Schattenbetrieb: Die Regeln schreiben jeden Abend mit, handeln aber nicht. Nur geprüfte Regeln dürfen handeln, das sind bisher keine.">
                {!h.schatten ? <p>Noch keine Stimmen (regeln_stimmen.csv fehlt).</p> : (
                  <>
                    <table>
                      <thead><tr><th>Kern-Regel</th><th>sagt heute</th><th>Daten vom</th></tr></thead>
                      <tbody>
                        {kern.map((r) => (
                          <tr key={r.regel}>
                            <td>{r.regel}{r.uebung && <span className="leise"> (Übung)</span>}</td>
                            <td>{r.maerkte > 1 ? `${r.maerkte_investiert} von ${r.maerkte} Märkten investiert`
                                                : r.investiert ? "investiert" : "draußen"}</td>
                            <td>{tag(r.datenstand)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    <p className="leise">
                      Weitere {andere.length} Schattenregeln aus älteren Modulen: {andereInvestiert} würden heute investieren.
                      Sie stehen auf der Seite „Kern“ ganz unten.
                    </p>
                  </>
                )}
              </Karte>

              <Karte titel="Die letzten Abendläufe" breit hinweis="Neueste oben. ACHTUNG = etwas ist schiefgegangen, Hinweis = zur Info.">
                {h.verlauf.length === 0 ? <p>Noch keine.</p> : (
                  <table>
                    <thead><tr><th>Tag</th><th>Art</th><th>ACHTUNG</th><th>Hinweise</th><th>Konto am Ende</th><th>Lauf</th></tr></thead>
                    <tbody>
                      {h.verlauf.map((v) => (
                        <tr key={v.lauf_id}>
                          <td>{tag(v.tag)}</td>
                          <td>{v.modus}</td>
                          <td className={v.achtung ? "schlecht-text" : ""}>{v.achtung}</td>
                          <td>{v.hinweise}</td>
                          <td>{zahl(v.equity)}</td>
                          <td className="leise">{v.lauf_id}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Karte>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
