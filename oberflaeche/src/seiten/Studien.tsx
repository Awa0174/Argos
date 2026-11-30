// Seite "Studien": alle gezaehlten Studien mit Urteil, Hauptzahl und Bericht.
// Welcher Lauf zaehlt und das Urteil stehen in status/studien.json (von Hand gepflegt),
// Zahlen und Bericht kommen aus laufzettel_studien.jsonl und dem Ordner ergebnisse/ der Studie.
import { tag, zeitpunkt } from "../format";
import { Markdown } from "../markdown";
import { MitDaten } from "../teile";
import type { ArgosDaten, StudienLauf } from "../typen";

function Urteil(props: { urteil: string }) {
  const klasse = props.urteil.replace(/\s+/g, "-").replace("ä", "ae");
  return <span className={`urteil urteil-${klasse}`}>{props.urteil}</span>;
}

function Lauf(props: { lauf: StudienLauf; titel: string }) {
  return (
    <div className="studie-lauf">
      <div className="leise">
        {props.titel}: Lauf {props.lauf.lauf_id}, {zeitpunkt(props.lauf.zeit)}
        {props.lauf.bericht_datei && <> · Datei <code>{props.lauf.bericht_datei}</code></>}
      </div>
      {props.lauf.bericht ? <div className="md-rahmen"><Markdown text={props.lauf.bericht} /></div>
                          : <p className="leise">Der Bericht liegt nicht auf diesem Rechner.</p>}
    </div>
  );
}

export function Studien(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.studien}>
        {(s) => {
          const belegt = s.studien.filter((x) => x.urteil === "bestätigt").length;
          return (
            <>
              <section className="karte breit erklaerung">
                <h3>{s.studien.length} Studien, {belegt === 0 ? "bisher keine mit Beleg" : `${belegt} mit Beleg`}</h3>
                <p>
                  Jede Studie hatte vorher aufgeschriebene Regeln, genau einen zählenden Lauf und einen verschlossenen Holdout.
                  Dass die meisten nichts belegen, ist normal: So sieht ehrliches Testen aus. Ein Treffer, den man sich
                  schöngerechnet hat, wäre teurer.
                </p>
                <div className="urteil-legende">
                  {Object.entries(s.urteile).map(([u, text]) => (
                    <div key={u}><Urteil urteil={u} /> <span className="leise">{text}</span></div>
                  ))}
                </div>
                {!s.laufzettel_da && <p className="leise">laufzettel_studien.jsonl fehlt auf diesem Rechner: Zahlen und Berichte fehlen.</p>}
              </section>
              <section className="karte breit">
                {s.studien.map((x) => (
                  <details key={x.studie} className="studie">
                    <summary>
                      <span className="studie-name">{x.studie}</span>
                      <Urteil urteil={x.urteil} />
                      <span className="leise">{tag(x.datum)}</span>
                      <span className="studie-haupt">{x.haupt ?? x.lauf?.haupt ?? ""}</span>
                    </summary>
                    <div className="studie-inhalt">
                      <p><strong>Idee:</strong> {x.kern}</p>
                      <p>{x.notiz}{x.pr ? <span className="leise"> (PR {x.pr})</span> : null}</p>
                      {x.lauf && <Lauf lauf={x.lauf} titel="Zählender Lauf" />}
                      {x.weitere.map((w) => <Lauf key={w.lauf_id} lauf={w} titel={w.studie ?? "Weiterer Lauf"} />)}
                    </div>
                  </details>
                ))}
              </section>
            </>
          );
        }}
      </MitDaten>
    </div>
  );
}
