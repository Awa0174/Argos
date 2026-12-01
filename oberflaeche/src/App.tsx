// Rahmen der Oberflaeche: laedt daten.json einmal und zeigt die Seiten als Reiter.
import { useEffect, useState } from "react";
import { Heute } from "./seiten/Heute";
import { Ideen } from "./seiten/Ideen";
import { Kern } from "./seiten/Kern";
import { Paper } from "./seiten/Paper";
import { Studien } from "./seiten/Studien";
import { Icon, type IconName } from "./teile";
import type { ArgosDaten } from "./typen";

// Neue Seite? Hier eine Zeile ergaenzen und die Datei in src/seiten/ anlegen.
// abschnitt = welcher Teil von daten.json zur Seite gehoert (fuer den roten Fehlerpunkt am Reiter).
const SEITEN: { id: string; titel: string; Seite: (p: { daten: ArgosDaten }) => JSX.Element;
                abschnitt: keyof ArgosDaten["abschnitte"]; icon: IconName }[] = [
  { id: "heute", titel: "Heute", Seite: Heute, abschnitt: "heute", icon: "heute" },
  { id: "kern", titel: "Kern", Seite: Kern, abschnitt: "kern", icon: "kern" },
  { id: "paper", titel: "Paper & Risiko", Seite: Paper, abschnitt: "paper", icon: "paper" },
  { id: "studien", titel: "Studien", Seite: Studien, abschnitt: "studien", icon: "studien" },
  { id: "ideen", titel: "Ideen", Seite: Ideen, abschnitt: "ideen", icon: "ideen" },
];

// Hell / dunkel: "auto" folgt der Windows-Einstellung. Die Wahl merkt sich der Browser (falls er darf).
type Thema = "auto" | "light" | "dark";
function themaLesen(): Thema {
  try { const t = localStorage.getItem("argos-thema"); return t === "light" || t === "dark" ? t : "auto"; }
  catch { return "auto"; }
}
function themaSetzen(t: Thema) {
  if (t === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", t);
  try { localStorage.setItem("argos-thema", t); } catch { /* privater Modus: dann eben nicht merken */ }
}
const THEMA_TEXT: Record<Thema, string> = { auto: "Automatisch", light: "Hell", dark: "Dunkel" };

export function App() {
  const [daten, setDaten] = useState<ArgosDaten | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [seite, setSeite] = useState(() => location.hash.slice(1) || "heute");
  const [thema, setThema] = useState<Thema>(themaLesen);
  useEffect(() => themaSetzen(thema), [thema]);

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
    window.scrollTo(0, 0);
  }

  const aktuell = SEITEN.find((s) => s.id === seite) ?? SEITEN[0];
  const naechstes: Record<Thema, Thema> = { auto: "light", light: "dark", dark: "auto" };
  return (
    <div className="seite">
      <header>
        <div className="kopf-innen">
          <div className="marke-kopf">
            <span className="logo">
              <span className="logo-zeichen"><Icon name="auge" /></span>
              <span>Argos<span className="punkt-gruen">.</span></span> <small className="mono">dein Trading-Labor</small>
            </span>
            <div className="kopf-rechts">
              {daten && <span title="Wann die Daten zuletzt gelesen wurden">Stand {daten.lokal_aufgefrischt ?? daten.erzeugt}</span>}
              {daten?.demo && <span className="demo-marke" title="Die Seite Kern wurde mit --demo gerechnet">Kern: künstliche Kurse</span>}
              <button className="knopf" onClick={() => setThema(naechstes[thema])} title="Hell oder dunkel umschalten">
                <Icon name={thema === "dark" ? "mond" : "sonne"} />{THEMA_TEXT[thema]}
              </button>
            </div>
          </div>
          <nav>
            {SEITEN.map((s) => (
              <button key={s.id} className={s.id === aktuell.id ? "aktiv" : ""} onClick={() => wechseln(s.id)}>
                <Icon name={s.icon} />
                {s.titel}
                {daten && daten.abschnitte[s.abschnitt]?.ok === false && (
                  <span className="fehler-punkt" title="Hier gab es einen Fehler" />
                )}
              </button>
            ))}
          </nav>
        </div>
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
      <footer>
        <Icon name="schild" />
        Diese Seite liest nur. Sie handelt nicht und verbindet sich nicht mit MetaTrader.
      </footer>
    </div>
  );
}
