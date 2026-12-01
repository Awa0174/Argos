// Seite "Heute": die Startseite. Lief der Abendlauf? Ist etwas gesperrt? Was sagen die Regeln?
// Liest nur Dateien (abendberichte.jsonl, regeln_stimmen.csv). Verbindet NICHT mit MetaTrader.
import { tag, zahl, zeitpunkt } from "../format";
import { Begriff, Icon, Karte, Lesehilfe, MitDaten, Seitenkopf, Status } from "../teile";
import type { ArgosDaten, Heute as HeuteDaten } from "../typen";

const BANNER = {
  gruen: { ton: "gut", icon: "ok", titel: "Alles in Ordnung" },
  gelb: { ton: "gelb", icon: "warnung", titel: "Bitte kurz ansehen" },
  rot: { ton: "schlecht", icon: "stopp", titel: "Achtung, hier stimmt etwas nicht" },
} as const;

function stundenSeit(iso: string | undefined): number | null {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  return isNaN(t) ? null : (Date.now() - t) / 3_600_000;
}

function Verlauf(props: { h: HeuteDaten }) {
  const laeufe = [...props.h.verlauf].reverse();          // aelteste links, neueste rechts
  return (
    <Karte titel="Die letzten Abendläufe" icon="uhr" breit
           hinweis="Ein Kästchen pro Lauf, der neueste rechts. Fahr mit der Maus darüber für Details.">
      {laeufe.length === 0 ? <p>Noch keine.</p> : (
        <>
          <div className="punkte">
            {laeufe.map((v) => {
              const art = v.achtung ? "schlecht" : v.modus === "probeorder" ? "probe" : "gut";
              return (
                <div key={v.lauf_id} className={`lauf-punkt ${art}`}
                     title={`${tag(v.tag)} · ${v.modus} · ${v.achtung} ACHTUNG, ${v.hinweise} Hinweis(e) · Konto ${zahl(v.equity)}`}>
                  {v.tag.slice(8, 10)}
                </div>
              );
            })}
          </div>
          <div className="legende abstand">
            <span><span className="farbfeld" style={{ background: "var(--gut)" }} />ohne Probleme</span>
            <span><span className="farbfeld" style={{ background: "var(--schlecht)" }} />mit ACHTUNG</span>
            <span><span className="farbfeld" style={{ background: "var(--linie)" }} />Probeauftrag (Technik-Test)</span>
          </div>
        </>
      )}
    </Karte>
  );
}

export function Heute(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <Seitenkopf icon="heute" titel="Heute" kicker="Abendlauf · Sicherheit · Regeln">
        Alles Wichtige auf einen Blick: Lief der Abendlauf? Ist etwas gesperrt? Was sagen die Regeln?
      </Seitenkopf>
      <MitDaten abschnitt={props.daten.abschnitte.heute}>
        {(h) => {
          const l = h.lauf;
          const b = BANNER[h.ampel.farbe];
          const stunden = stundenSeit(l?.zeit_ende);
          const kern = h.schatten?.regeln.filter((r) => r.kern) ?? [];
          const andere = h.schatten?.regeln.filter((r) => !r.kern) ?? [];
          return (
            <>
              <section className={`banner breit ton-${b.ton}`}>
                <div className={`status ton-${b.ton}`}><div className="status-symbol"><Icon name={b.icon} /></div></div>
                <div>
                  <div className="banner-titel">{b.titel}</div>
                  {h.ampel.gruende.length === 0
                    ? <div>Der letzte Abendlauf lief sauber durch. Keine Notbremse, keine Kaufsperre.</div>
                    : <ul>{h.ampel.gruende.map((g, i) => <li key={i}>{g}</li>)}</ul>}
                </div>
              </section>

              <div className="raster-3 breit">
                <section className="karte">
                  <Status ton={!l ? "schlecht" : stunden !== null && stunden > 36 ? "gelb" : "gut"} icon="uhr"
                          titel="Letzter Abendlauf"
                          wert={l ? zeitpunkt(l.zeit_ende) : "noch keiner"}
                          klein={stunden !== null
                            ? (stunden < 1 ? "vor weniger als einer Stunde" : stunden < 48 ? `vor ${Math.round(stunden)} Stunden` : `vor ${Math.round(stunden / 24)} Tagen`)
                            : "läuft täglich um 23:30"} />
                </section>
                <section className="karte">
                  <Status ton={h.notaus ? "schlecht" : h.kaufsperre ? "gelb" : "gut"} icon="schild" titel="Sicherheit"
                          wert={h.notaus ? "Notbremse AN" : h.kaufsperre ? "Kaufsperre AN" : "Alles frei"}
                          klein={<><Begriff wort="notaus">Notbremse</Begriff> {h.notaus ? "an" : "aus"} · <Begriff wort="kaufsperre">Kaufsperre</Begriff> {h.kaufsperre ? "an" : "aus"}</>} />
                </section>
                <section className="karte">
                  <Status ton="neutral" icon="konto" titel={`Demokonto${l?.konto.waehrung ? ` (${l.konto.waehrung})` : ""}`}
                          wert={l ? zahl(l.konto.equity) : "–"}
                          klein={l ? (l.positionen ? `${l.positionen} offene Position(en)` : "keine offene Position") : undefined} />
                </section>
              </div>

              <Karte titel="Was die Regeln heute sagen" icon="kern"
                     hinweis={<>Alle Regeln laufen im <Begriff wort="schatten">Schattenbetrieb</Begriff>: Sie sagen jeden Abend, was sie tun würden, handeln aber nicht.</>}>
                {!h.schatten ? <p>Noch keine Stimmen (regeln_stimmen.csv fehlt).</p> : (
                  <>
                    <ul className="regel-liste">
                      {kern.map((r) => (
                        <li key={r.regel}>
                          <span className="regel-name">{r.regel}</span>
                          {r.maerkte > 1 ? (
                            <>
                              <span className="balken klein"><div style={{ width: `${(100 * r.maerkte_investiert) / r.maerkte}%` }} /></span>
                              <span className={`marke ${r.maerkte_investiert ? "gut" : ""}`}>{r.maerkte_investiert} von {r.maerkte} Märkten drin</span>
                            </>
                          ) : (
                            <span className={`marke ${r.investiert ? "gut" : ""}`}>{r.investiert ? "drin" : "draußen"}</span>
                          )}
                          {r.uebung && <span className="marke"><Begriff wort="uebung">Übung</Begriff></span>}
                        </li>
                      ))}
                    </ul>
                    <p className="leise abstand">
                      Daten vom {tag(kern[0]?.datenstand)}. Dazu laufen {andere.length} ältere Regeln mit,
                      davon würden {andere.filter((r) => r.investiert).length} heute kaufen. Sie stehen auf der Seite „Kern“ ganz unten.
                    </p>
                  </>
                )}
              </Karte>

              <Karte titel="Märkte beim letzten Lauf" icon="paper"
                     hinweis={l ? `Lauf ${l.lauf_id}. „Kein Einstieg“ heißt: Es gab heute nichts zu kaufen.` : undefined}>
                {!l ? <p>Noch kein Lauf.</p> : (
                  <>
                    <table>
                      <thead><tr><th>Markt</th><th>letzter Kurs</th><th>vom</th><th>Ergebnis</th></tr></thead>
                      <tbody>
                        {l.symbole.map((s) => (
                          <tr key={s.symbol}>
                            <td><strong>{s.symbol}</strong></td>
                            <td>{zahl(s.schluss)}</td>
                            <td>{tag(s.letzte_kerze)}</td>
                            <td>{s.status?.split("->").pop()?.trim() ?? "–"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {l.auffaelligkeiten.length > 0 && (
                      <ul className="regel-liste abstand">
                        {l.auffaelligkeiten.map((a, i) => (
                          <li key={i}><span className={`marke ${a.stufe === "ACHTUNG" ? "schlecht" : "akzent"}`}>{a.stufe}</span> {a.text}</li>
                        ))}
                      </ul>
                    )}
                  </>
                )}
              </Karte>

              <Verlauf h={h} />

              <Lesehilfe>
                <ul>
                  <li><strong>Grün</strong> heißt: Der Abendlauf hat gestern Nacht funktioniert und nichts ist gesperrt. Du musst nichts tun.</li>
                  <li><strong>Gelb</strong> heißt: Etwas ist ungewöhnlich, zum Beispiel lief der Abendlauf länger nicht (Laptop aus?). Kein Grund zur Sorge, aber schau es dir an.</li>
                  <li><strong>Rot</strong> heißt: Ein Lauf meldet ein Problem, oder die Notbremse ist an. Dann lohnt ein Blick in den Abendbericht (<code>python abendbericht.py</code>).</li>
                  <li>Gehandelt wird nur mit Spielgeld auf dem Demokonto, und nur von Regeln, die ihren Test bestanden haben. Das sind bisher keine.</li>
                </ul>
              </Lesehilfe>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
