// Seite "Kern": Wie laufen Trend-Korb und SMA 200 im Schattenbetrieb seit Beginn des Mitschreibens?
// Gerechnet von schatten_auswerten.py (ueber oberflaeche_daten.py). Diese Seite zeigt nur.
import { prozent, tag, zahl } from "../format";
import { Kachel, Karte, MitDaten } from "../teile";
import type { ArgosDaten, KernRegel } from "../typen";

function Fortschritt(props: { tage: number; ziel: number }) {
  const anteil = Math.min(props.tage / props.ziel, 1);
  return (
    <div className="fortschritt" title={`${props.tage} von ${props.ziel} Handelstagen`}>
      <div style={{ width: `${anteil * 100}%` }} />
    </div>
  );
}

function RegelKarte(props: { r: KernRegel; minTage: number }) {
  const r = props.r;
  if (r.tage === null) {
    return <Karte titel={r.regel}><p>{r.hinweis || "Noch nichts zu rechnen."}</p></Karte>;
  }
  const fehlen = Math.max(props.minTage - r.tage, 0);
  return (
    <Karte titel={r.regel} hinweis={`Seit ${tag(r.von)} bis ${tag(r.bis)}, ${r.maerkte ?? "?"} Markt/Märkte, nach Kosten.`}>
      <div className="kacheln">
        <Kachel name="Regel" wert={prozent(r.rendite)} />
        <Kachel name="Einfach halten" wert={prozent(r.halten)} />
        <Kachel name="Sharpe" wert={zahl(r.sharpe)} klein={`± ${zahl(r.unsicherheit, 1)} Unsicherheit`} />
      </div>
      <Fortschritt tage={r.tage} ziel={props.minTage} />
      <p className="leise">
        {fehlen > 0
          ? `${r.tage} von ${props.minTage} Handelstagen. Noch etwa ${fehlen} Handelstage, bis die Zahl etwas aussagt.`
          : `${r.tage} Handelstage: Ab jetzt wird die Zahl langsam brauchbar.`}
      </p>
      {r.hinweis && <p className="leise">Hinweis: {r.hinweis}</p>}
    </Karte>
  );
}

export function Kern(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.kern}>
        {(k) => {
          const kern = k.regeln.filter((r) => r.kern);
          const andere = k.regeln.filter((r) => !r.kern);
          return (
            <>
              <section className="karte breit erklaerung">
                <h3>Was ist der Kern?</h3>
                <p>
                  Breit im Markt bleiben und bei Abwärtstrends aussteigen (Trendfilter). Ziel ist ungefähr die Marktrendite
                  mit kleineren Einbrüchen. Die Regeln handeln nicht, sie schreiben jeden Abend nur mit, was sie tun würden.
                  Diese Tage kannte beim Bauen niemand, darum ist das der ehrlichste Test.
                </p>
                <p className="leise">
                  Wichtig: Ein paar Wochen sagen nichts. Erst nach etwa {k.min_tage} Handelstagen (ein Jahr) lässt sich
                  Zufall von Können unterscheiden. Bitte bis dahin keine Regel wegen dieser Zahlen ändern.
                </p>
              </section>
              {k.hinweise.map((h, i) => <div key={i} className="fehlerbox breit">{h}</div>)}
              {kern.length === 0 && (
                <Karte titel="Noch keine Kern-Regel" breit>
                  <p>In den Stimmen steht noch keine der Kern-Regeln ({(k.kern_namen ?? []).join(", ")}).</p>
                </Karte>
              )}
              {kern.map((r) => <RegelKarte key={r.regel} r={r} minTage={k.min_tage} />)}
              <section className="karte breit">
                <details>
                  <summary><strong>Weitere {andere.length} Schattenregeln</strong> <span className="leise">(ältere Module, laufen nur mit)</span></summary>
                  <div className="scroll">
                    <table>
                      <thead><tr><th>Regel</th><th>Tage</th><th>Regel</th><th>Halten</th><th>Sharpe</th><th>±</th><th>Hinweis</th></tr></thead>
                      <tbody>
                        {andere.map((r) => (
                          <tr key={r.regel}>
                            <td>{r.regel}</td>
                            <td>{r.tage ?? "–"}</td>
                            <td>{prozent(r.rendite)}</td>
                            <td>{prozent(r.halten)}</td>
                            <td>{zahl(r.sharpe)}</td>
                            <td>{zahl(r.unsicherheit, 1)}</td>
                            <td className="leise">{r.hinweis}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </section>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
