// Rahmen der Oberflaeche: laedt daten.json einmal und zeigt die Seiten als Reiter.
import { useEffect, useState } from "react";
import { Backtest } from "./seiten/Backtest";
import { Berichte } from "./seiten/Berichte";
import { Paper } from "./seiten/Paper";
import { Signale } from "./seiten/Signale";
import { Uebersicht } from "./seiten/Uebersicht";
import { Validierung } from "./seiten/Validierung";
import type { ArgosDaten } from "./typen";

// Neue Seite? Hier eine Zeile ergaenzen und die Datei in src/seiten/ anlegen.
const SEITEN = [
  { id: "uebersicht", titel: "Übersicht", Seite: Uebersicht },
  { id: "backtest", titel: "Backtest & Risiko", Seite: Backtest },
  { id: "signale", titel: "Gold-Signale", Seite: Signale },
  { id: "validierung", titel: "Validierung", Seite: Validierung },
  { id: "paper", titel: "Paper Trading", Seite: Paper },
  { id: "berichte", titel: "Berichte", Seite: Berichte },
];

export function App() {
  const [daten, setDaten] = useState<ArgosDaten | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [seite, setSeite] = useState(() => location.hash.slice(1) || "uebersicht");

  useEffect(() => {
    fetch("daten.json", { cache: "no-store" })
      .then((antwort) => {
        if (!antwort.ok) throw new Error(`daten.json nicht gefunden (HTTP ${antwort.status})`);
        return antwort.json();
      })
      .then(setDaten)
      .catch((e: Error) => setFehler(e.message));
    // Zurueck-Knopf im Browser oder Link mit #seite -> Reiter wechseln
    const beiHash = () => setSeite(location.hash.slice(1) || "uebersicht");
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
              Stand {daten.erzeugt}
              {daten.demo && <span className="demo-marke">KÜNSTLICHE KURSE</span>}
            </span>
          )}
        </div>
        <nav>
          {SEITEN.map((s) => (
            <button key={s.id} className={s.id === aktuell.id ? "aktiv" : ""} onClick={() => wechseln(s.id)}>
              {s.titel}
              {daten && s.id !== "uebersicht" && <Punkt daten={daten} id={s.id} />}
            </button>
          ))}
        </nav>
      </header>
      <main>
        {fehler && (
          <div className="fehlerbox">
            <strong>{fehler}</strong>
            <p>Starte zuerst im Ordner trading_ki: <code>python oberflaeche_starten.py --demo</code></p>
          </div>
        )}
        {!daten && !fehler && <p className="hinweis">Lade daten.json …</p>}
        {daten && <aktuell.Seite daten={daten} />}
      </main>
    </div>
  );
}

/** Kleiner roter Punkt am Reiter, wenn der Abschnitt einen Fehler hatte. */
function Punkt(props: { daten: ArgosDaten; id: string }) {
  const zuordnung: Record<string, (keyof ArgosDaten["abschnitte"])[]> = {
    backtest: ["backtest", "risiko"], signale: ["signale"], validierung: ["validierung"],
    paper: ["paper"], berichte: ["berichte"],
  };
  const kaputt = (zuordnung[props.id] ?? []).some((k) => props.daten.abschnitte[k]?.ok === false);
  return kaputt ? <span className="fehler-punkt" title="Hier gab es einen Fehler" /> : null;
}
