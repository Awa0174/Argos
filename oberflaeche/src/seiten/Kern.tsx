// Seite "Kern": Wie laufen Trend-Korb und SMA 200 im Schattenbetrieb seit Beginn des Mitschreibens?
// Gerechnet von schatten_auswerten.py (ueber oberflaeche_daten.py). Diese Seite zeigt nur.
import { prozent, tag, zahl } from "../format";
import { Begriff, Kachel, Karte, Lesehilfe, MitDaten, Seitenkopf } from "../teile";
import type { ArgosDaten, KernRegel } from "../typen";

function RegelKarte(props: { r: KernRegel; minTage: number }) {
  const r = props.r;
  if (r.tage === null) {
    return <Karte titel={r.regel} icon="kern"><p>{r.hinweis || "Noch nichts zu rechnen."}</p></Karte>;
  }
  const fehlen = Math.max(props.minTage - r.tage, 0);
  const anteil = Math.min(r.tage / props.minTage, 1);
  return (
    <Karte titel={r.regel} icon="kern"
           hinweis={`Mitgeschrieben vom ${tag(r.von)} bis ${tag(r.bis)} · ${r.maerkte ?? "?"} ${r.maerkte === 1 ? "Markt" : "Märkte"} · nach Kosten`}>
      <div className="kacheln">
        <Kachel name="Mit Regel" wert={prozent(r.rendite)} />
        <Kachel name="Einfach gehalten" wert={prozent(r.halten)} />
        <Kachel name="Sharpe" wert={zahl(r.sharpe)} klein={`± ${zahl(r.unsicherheit, 1)}`} />
      </div>
      <div className="leise" style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
        <span>Aussagekraft</span><span>{r.tage} von {props.minTage} Handelstagen</span>
      </div>
      <div className="balken"><div style={{ width: `${anteil * 100}%` }} /></div>
      <p className="leise">
        {fehlen > 0
          ? `Noch etwa ${fehlen} Handelstage (rund ${Math.ceil(fehlen / 21)} Monate), bis die Zahl etwas aussagt.`
          : "Genug Tage: Ab jetzt wird die Zahl langsam brauchbar."}
      </p>
      {/* "zu kurz" sagt schon der Balken; nur andere Hinweise zeigen */}
      {r.hinweis.replace(/zu kurz fuer eine Aussage;? ?/, "") && (
        <p className="leise">Hinweis: {r.hinweis.replace(/zu kurz fuer eine Aussage;? ?/, "")}</p>
      )}
    </Karte>
  );
}

export function Kern(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <Seitenkopf icon="kern" titel="Kern" kicker="Trendfilter · Schattenbetrieb">
        Deine Hauptstrategie: breit im Markt bleiben und bei Abwärtstrends aussteigen. Hier siehst du, wie sie sich seit
        dem Start im echten Leben schlägt.
      </Seitenkopf>
      <MitDaten abschnitt={props.daten.abschnitte.kern}>
        {(k) => {
          const kern = k.regeln.filter((r) => r.kern);
          const andere = k.regeln.filter((r) => !r.kern);
          return (
            <>
              <Lesehilfe>
                <ul>
                  <li>Die Regeln arbeiten mit einem <Begriff wort="trendfilter">Trendfilter</Begriff>. Ziel: ungefähr so viel wie der Markt, aber mit kleineren Einbrüchen.</li>
                  <li>Sie laufen im <Begriff wort="schatten">Schattenbetrieb</Begriff>. Diese Tage kannte beim Bauen niemand. Darum ist das der ehrlichste Test, den es gibt.</li>
                  <li><strong>Mit Regel</strong> gegen <strong>Einfach gehalten</strong>: Wie viel hätte die Regel gebracht, und wie viel einfaches Kaufen und Liegenlassen?</li>
                  <li>Der <Begriff wort="sharpe">Sharpe</Begriff> mit seiner <Begriff wort="unsicherheit">Unsicherheit</Begriff> zeigt, wie viel Zufall noch drinsteckt.</li>
                  <li><strong>Wichtig:</strong> Erst nach etwa {k.min_tage} Handelstagen (ein Jahr) lässt sich Zufall von Können trennen. Bis dahin bitte keine Regel wegen dieser Zahlen ändern.</li>
                </ul>
              </Lesehilfe>
              {k.hinweise.map((h, i) => <div key={i} className="fehlerbox breit">{h}</div>)}
              {kern.length === 0 && (
                <Karte titel="Noch keine Kern-Regel" breit>
                  <p>In den Stimmen steht noch keine der Kern-Regeln ({(k.kern_namen ?? []).join(", ")}).</p>
                </Karte>
              )}
              {kern.map((r) => <RegelKarte key={r.regel} r={r} minTage={k.min_tage} />)}
              <section className="karte breit">
                <details>
                  <summary>
                    <strong>{andere.length} weitere Regeln laufen nebenher mit</strong>{" "}
                    <span className="leise">(aus älteren Bausteinen, nur zur Beobachtung)</span>
                  </summary>
                  <div className="scroll">
                    <table>
                      <thead><tr><th>Regel</th><th className="zahl">Tage</th><th className="zahl">Mit Regel</th><th className="zahl">Gehalten</th><th className="zahl">Sharpe</th><th className="zahl">±</th><th>Hinweis</th></tr></thead>
                      <tbody>
                        {andere.map((r) => (
                          <tr key={r.regel}>
                            <td>{r.regel}</td>
                            <td className="zahl">{r.tage ?? "–"}</td>
                            <td className="zahl">{prozent(r.rendite)}</td>
                            <td className="zahl">{prozent(r.halten)}</td>
                            <td className="zahl">{zahl(r.sharpe)}</td>
                            <td className="zahl">{zahl(r.unsicherheit, 1)}</td>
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
