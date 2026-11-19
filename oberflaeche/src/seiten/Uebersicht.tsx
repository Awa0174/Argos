// Seite "Uebersicht": Was ist gebaut, was laeuft schon, was fehlt noch? Plus Testergebnisse.
import { useState } from "react";
import { Kachel, Karte, MitDaten } from "../teile";
import type { ArgosDaten, Baustein, Status, TestDatei } from "../typen";

// Reihenfolge und Farbe der Zustaende (Schluessel wie in status/bausteine.json)
const ZUSTAENDE: { schluessel: string; titel: string }[] = [
  { schluessel: "echt", titel: "Läuft mit echten Daten" },
  { schluessel: "kuenstlich", titel: "Gebaut, nur künstlich getestet" },
  { schluessel: "wartet_auf_awa", titel: "Wartet auf dich" },
  { schluessel: "teilweise", titel: "Teilweise" },
  { schluessel: "nicht_gebaut", titel: "Bewusst nicht gebaut" },
  { schluessel: "fehlt", titel: "Fehlt noch" },
];

function Tests(props: { dateien: TestDatei[] }) {
  const gesamt = props.dateien.reduce((s, d) => s + d.anzahl, 0);
  const kaputt = props.dateien.reduce((s, d) => s + d.fehlgeschlagen, 0);
  return (
    <Karte titel="Tests auf diesem Rechner" hinweis="Jede Testdatei wurde gerade eben ausgeführt.">
      <div className="kacheln">
        <Kachel name="Tests gesamt" wert={String(gesamt)} />
        <Kachel name="Fehlgeschlagen" wert={String(kaputt)} gut={kaputt === 0} />
      </div>
      <table>
        <thead><tr><th>Datei</th><th>Tests</th><th>Ergebnis</th><th>Dauer</th></tr></thead>
        <tbody>
          {props.dateien.map((d) => (
            <tr key={d.datei}>
              <td><code>{d.datei}</code></td>
              <td>{d.anzahl}</td>
              <td className={d.ok ? "gut-text" : "schlecht-text"}>
                {d.ok ? "OK" : `${d.fehlgeschlagen} fehlgeschlagen`}
                {!d.ok && <details><summary>Ausgabe</summary><pre>{d.ausgabe}</pre></details>}
              </td>
              <td>{d.sekunden} s</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Karte>
  );
}

function BausteinKarte(props: { b: Baustein; onWahl: (b: Baustein) => void; gewaehlt: boolean }) {
  const { b } = props;
  return (
    <button className={`baustein z-${b.zustand}` + (props.gewaehlt ? " gewaehlt" : "")}
            onClick={() => props.onWahl(b)} title={b.name}>
      <span className="nr">{b.nr ?? "P"}</span>
      <span className="bname">{b.name}</span>
    </button>
  );
}

function Bausteine(props: { status: Status }) {
  const { status } = props;
  const [gewaehlt, setGewaehlt] = useState<Baustein | null>(null);
  const zaehler = (z: string) => status.bausteine.filter((b) => b.zustand === z).length;
  return (
    <>
      <Karte titel={`Alle Bausteine (Stand ${status.stand})`} breit
             hinweis="Klick auf einen Baustein zeigt Datei, Notiz und was er noch braucht.">
        <div className="legende">
          {ZUSTAENDE.map((z) => (
            <span key={z.schluessel} className="legende-eintrag" title={status.zustaende[z.schluessel] ?? ""}>
              <span className={`farbfeld z-${z.schluessel}`} /> {z.titel}: <strong>{zaehler(z.schluessel)}</strong>
            </span>
          ))}
        </div>
        {gewaehlt && (
          <div className="detail">
            <strong>{gewaehlt.nr ? `${gewaehlt.nr}. ` : ""}{gewaehlt.name}</strong>
            <span className={`marke z-${gewaehlt.zustand}`}>{status.zustaende[gewaehlt.zustand] ?? gewaehlt.zustand}</span>
            {gewaehlt.datei && <div>Datei: <code>{gewaehlt.datei}</code></div>}
            {gewaehlt.braucht && <div>Braucht: <code>{gewaehlt.braucht}</code></div>}
            {gewaehlt.notiz && <div>{gewaehlt.notiz}</div>}
          </div>
        )}
        {status.kategorien.map((k) => (
          <div key={k.id} className="kategorie">
            <div className="kategorie-kopf">
              <strong>{k.id} · {k.name}</strong>
              <span className="leise">Ideen {k.bereich}</span>
              <span className={"marke " + (k.ort === "main" ? "z-echt" : "z-teilweise")}>{k.ort}</span>
              {k.tests && <span className="leise">{k.tests.anzahl} Tests {k.tests.ergebnis}</span>}
            </div>
            <div className="baustein-raster">
              {status.bausteine.filter((b) => b.kategorie === k.id).map((b) => (
                <BausteinKarte key={`${b.nr}-${b.name}`} b={b} onWahl={setGewaehlt}
                               gewaehlt={gewaehlt === b} />
              ))}
            </div>
          </div>
        ))}
      </Karte>
    </>
  );
}

export function Uebersicht(props: { daten: ArgosDaten }) {
  const a = props.daten.abschnitte;
  return (
    <div className="raster">
      <MitDaten abschnitt={a.status}>
        {(s) => s ? <Bausteine status={s} /> : (
          <Karte titel="Bestandsaufnahme fehlt" breit
                 hinweis="Die Datei status/bausteine.json liegt noch nicht im Ordner. Sobald sie da ist, erscheinen hier alle 90 Bausteine." >
            <span />
          </Karte>
        )}
      </MitDaten>
      {a.tests && <MitDaten abschnitt={a.tests}>{(t) => <Tests dateien={t.dateien} />}</MitDaten>}
      <Karte titel="Was in den Abschnitten passiert ist" hinweis="Rechenzeit je Abschnitt in oberflaeche_daten.py.">
        <table>
          <tbody>
            {Object.entries(a).map(([name, ab]) => (
              <tr key={name}>
                <td>{name}</td>
                <td className={ab?.ok ? "gut-text" : "schlecht-text"}>{ab?.ok ? "OK" : "Fehler"}</td>
                <td>{ab?.sekunden} s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Karte>
    </div>
  );
}
