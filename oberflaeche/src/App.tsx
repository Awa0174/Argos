// Rahmen der Oberflaeche: laedt daten.json einmal und zeigt die Seiten als Reiter.
import { useEffect, useState } from "react";
import { Heute } from "./seiten/Heute";
import { Ideen } from "./seiten/Ideen";
import { Kern } from "./seiten/Kern";
import { Paper } from "./seiten/Paper";
import { Studien } from "./seiten/Studien";
import type { ArgosDaten } from "./typen";

// Neue Seite? Hier eine Zeile ergaenzen und die Datei in src/seiten/ anlegen.
// abschnitt = welcher Teil von daten.json zur Seite gehoert (fuer den roten Fehlerpunkt am Reiter).
const SEITEN = [
  { id: "heute", titel: "Heute", Seite: Heute, abschnitt: "heute" },
  { id: "kern", titel: "Kern", Seite: Kern, abschnitt: "kern" },
  { id: "paper", titel: "Paper & Risiko", Seite: Paper, abschnitt: "paper" },
  { id: "studien", titel: "Studien", Seite: Studien, abschnitt: "studien" },
  { id: "ideen", titel: "Ideen", Seite: Ideen, abschnitt: "ideen" },
] as const;

export function App() {
  const [daten, setDaten] = useState<ArgosDaten | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [seite, setSeite] = useState(() => location.hash.slice(1) || "heute");

  useEffect(() => {
    fetch("daten.json", { cache: "no-store" })
      .then((antwort) => {
        if (!antwort.ok) throw new Error(`daten.json nicht gefunden (HTTP ${antwort.status})`);
        return antwort.json();
      })
      .then(setDaten)
      .catch((e: Error) => setFehler(e.message));
    // Zurueck-Knopf im Browser oder Link mit #seite -> Reiter wechseln
    const beiHash = () => setSeite(location.hash.slice(1) || "heute");
    window.addEventListener("hashchange", beiHash);
    return () => window.removeEventListener("hashchange", beiHash);
  }, []);

  function wechseln(id: string) {
    setSeite(id);
    history.replaceState(null, "", "#" + id);
  }

  const aktuell = SEITEN.find((s) => s.id === seite) ?? SEITEN[0];
  return (
    <div className="seite">
      <header>
        <div className="marke-kopf">
          <span className="logo">Argos</span>
          {daten && (
            <span className="leise">
              Stand {daten.lokal_aufgefrischt ?? daten.erzeugt}
              {daten.demo && <span className="demo-marke">SEITE KERN MIT KÜNSTLICHEN KURSEN</span>}
            </span>
          )}
        </div>
        <nav>
          {SEITEN.map((s) => (
            <button key={s.id} className={s.id === aktuell.id ? "aktiv" : ""} onClick={() => wechseln(s.id)}>
              {s.titel}
              {daten && daten.abschnitte[s.abschnitt]?.ok === false && (
                <span className="fehler-punkt" title="Hier gab es einen Fehler" />
              )}
            </button>
          ))}
        </nav>
      </header>
      <main>
        {fehler && (
          <div className="fehlerbox">
            <strong>{fehler}</strong>
            <p>Starte zuerst im Ordner trading_ki: <code>python oberflaeche_starten.py</code></p>
          </div>
        )}
        {!daten && !fehler && <p className="hinweis">Lade daten.json …</p>}
        {daten && <aktuell.Seite daten={daten} />}
      </main>
    </div>
  );
}
