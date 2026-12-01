// Seite "Studien": alle gezaehlten Studien mit Urteil, Hauptzahl und Bericht.
// Welcher Lauf zaehlt und das Urteil stehen in status/studien.json (von Hand gepflegt),
// Zahlen und Bericht kommen aus laufzettel_studien.jsonl und dem Ordner ergebnisse/ der Studie.
import { tag, zeitpunkt } from "../format";
import { Markdown } from "../markdown";
import { Begriff, Icon, Lesehilfe, MitDaten, Seitenkopf } from "../teile";
import type { ArgosDaten, StudienLauf } from "../typen";

// Farbe je Urteil (Name der CSS-Variable). Unbekanntes Urteil: grau.
const FARBE: Record<string, string> = {
  "bestätigt": "--gut", widerlegt: "--schlecht", "nicht bestätigt": "--schlecht",
  offen: "--gelb", "kein Beleg": "--gelb", ruht: "--text-leise",
};
const TON: Record<string, string> = {
  "bestätigt": "gut", widerlegt: "schlecht", "nicht bestätigt": "schlecht", offen: "gelb", "kein Beleg": "gelb", ruht: "",
};

function Urteil(props: { urteil: string }) {
  return <span className={`marke ${TON[props.urteil] ?? ""}`}>{props.urteil}</span>;
}

function Lauf(props: { lauf: StudienLauf; titel: string }) {
  return (
    <div className="abstand">
      <div className="leise">
        {props.titel}: Lauf {props.lauf.lauf_id}, {zeitpunkt(props.lauf.zeit)}
        {props.lauf.bericht_datei && <> · <code>{props.lauf.bericht_datei}</code></>}
      </div>
      {props.lauf.bericht ? <div className="md-rahmen"><Markdown text={props.lauf.bericht} /></div>
                          : <p className="leise">Der Bericht liegt nicht auf diesem Rechner.</p>}
    </div>
  );
}

export function Studien(props: { daten: ArgosDaten }) {
  return (
    <div className="raster">
      <Seitenkopf icon="studien" titel="Studien" kicker="Geprüfte Ideen · Urteile · Berichte">
        Jede Idee, die Argos geprüft hat, mit dem Ergebnis. Tipp eine Studie an, um den ganzen Bericht zu lesen.
      </Seitenkopf>
      <MitDaten abschnitt={props.daten.abschnitte.studien}>
        {(s) => {
          const belegt = s.studien.filter((x) => x.urteil === "bestätigt").length;
          const zaehlung = Object.keys(s.urteile).map((u) => [u, s.studien.filter((x) => x.urteil === u).length] as const);
          return (
            <>
              <section className="karte breit">
                <h3>{s.studien.length} Studien geprüft, {belegt === 0 ? "bisher keine mit Beleg" : `${belegt} mit Beleg`}</h3>
                <div className="urteil-balken" aria-hidden>
                  {s.studien.map((x) => (
                    <div key={x.studie} title={`${x.studie}: ${x.urteil}`}
                         style={{ flex: 1, background: `var(${FARBE[x.urteil] ?? "--linie"})` }} />
                  ))}
                </div>
                <div className="legende">
                  {zaehlung.filter(([, n]) => n > 0).map(([u, n]) => (
                    <span key={u} title={s.urteile[u]}>
                      <span className="farbfeld" style={{ background: `var(${FARBE[u] ?? "--linie"})` }} />{n} × {u}
                    </span>
                  ))}
                </div>
                {!s.laufzettel_da && <p className="leise">laufzettel_studien.jsonl fehlt auf diesem Rechner: Zahlen und Berichte fehlen.</p>}
              </section>

              <Lesehilfe>
                <ul>
                  <li>Jede Studie hatte <strong>vorher</strong> aufgeschriebene Regeln, genau einen zählenden Lauf und einen verschlossenen <Begriff wort="holdout">Holdout</Begriff>.</li>
                  <li>Die Hauptzahl ist meistens der Unterschied im <Begriff wort="sharpe">Sharpe</Begriff> gegen den Vergleich, dazu der <Begriff wort="p">p-Wert</Begriff>.</li>
                  {Object.entries(s.urteile).map(([u, text]) => <li key={u}><Urteil urteil={u} /> {text}</li>)}
                  <li>Dass die meisten Ideen nichts belegen, ist normal. So sieht ehrliches Testen aus. Ein schöngerechneter Treffer wäre am Ende teurer.</li>
                </ul>
              </Lesehilfe>

              <section className="karte breit" style={{ padding: "4px 14px" }}>
                {s.studien.map((x) => (
                  <details key={x.studie} className="studie">
                    <summary>
                      <span className="pfeil"><Icon name="rechts" /></span>
                      <span className="studie-name">{x.studie}</span>
                      <Urteil urteil={x.urteil} />
                      <span className="studie-idee">{x.kern}</span>
                      <span className="studie-haupt">{x.haupt ?? x.lauf?.haupt ?? ""}</span>
                    </summary>
                    <div className="studie-inhalt">
                      <p>{x.notiz}</p>
                      <p className="leise">Geprüft am {tag(x.datum)}{x.pr ? ` · PR ${x.pr}` : ""}</p>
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
