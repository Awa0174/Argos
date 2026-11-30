// Seite "Ideen": der Ideenkatalog (ideen/IDEENKATALOG.md) zum Lesen.
// Der Ideensucher sucht jeden Sonntag neue Ideen. Er testet nie. Awa entscheidet, was geprueft wird.
import { Markdown } from "../markdown";
import { MitDaten } from "../teile";
import type { ArgosDaten } from "../typen";

// Diese Abschnitte stehen offen oben, alle anderen eingeklappt darunter.
const OBEN = ["Neue Ideen", "Schon geprüft oder in Arbeit", "Verworfen"];
const NIE = ["Vorlage für eine Ideenkarte"];

export function Ideen(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.ideen}>
        {(d) => {
          if (!d.da) {
            return (
              <div className="fehlerbox breit">
                <strong>Der Ideenkatalog fehlt auf diesem Rechner.</strong>
                <p>Er gehört nach <code>trading_ki\ideen\IDEENKATALOG.md</code> (aus dem Repo).</p>
              </div>
            );
          }
          const oben = OBEN.map((t) => d.abschnitte.find((a) => a.titel === t)).filter((a) => a !== undefined);
          const rest = d.abschnitte.filter((a) => !OBEN.includes(a.titel) && !NIE.includes(a.titel));
          return (
            <>
              <section className="karte breit erklaerung">
                <h3>Ideenkatalog</h3>
                <p className="leise">
                  Stand der Datei: {d.geaendert}. Der Ideensucher trägt jeden Sonntag höchstens drei neue Ideen ein.
                  Er testet nie. Du entscheidest, welche Idee als Nächstes geprüft wird.
                </p>
              </section>
              {oben.map((a) => (
                <section key={a.titel} className="karte breit">
                  <h3>{a.titel}</h3>
                  <Markdown text={a.text} />
                </section>
              ))}
              {rest.map((a) => (
                <section key={a.titel} className="karte breit">
                  <details>
                    <summary><strong>{a.titel}</strong></summary>
                    <Markdown text={a.text} />
                  </details>
                </section>
              ))}
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
