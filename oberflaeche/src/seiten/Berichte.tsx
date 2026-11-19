// Seite "Berichte": die Textberichte der Startskripte, so wie sie im Ordner liegen.
import { useState } from "react";
import { Karte, MitDaten } from "../teile";
import type { ArgosDaten } from "../typen";

export function Berichte(props: { daten: ArgosDaten }) {
  const [wahl, setWahl] = useState(0);
  return (
    <div className="raster">
      <MitDaten abschnitt={props.daten.abschnitte.berichte}>
        {(liste) => liste.length === 0 ? (
          <Karte titel="Noch keine Berichte" breit>
            <p>Berichte entstehen, wenn du z. B. <code>python validierung_starten.py</code>, <code>python signale_validieren.py</code> oder <code>python makro_starten.py --demo</code> startest.</p>
          </Karte>
        ) : (
          <Karte titel="Berichte" breit hinweis="Lade die Oberfläche neu (oberflaeche_starten.py), nachdem du ein Skript erneut gestartet hast.">
            <div className="schalter">
              {liste.map((b, i) => (
                <button key={b.datei} className={i === wahl ? "an" : "aus"} onClick={() => setWahl(i)}>
                  {b.datei} <span className="leise">({b.geaendert})</span>
                </button>
              ))}
            </div>
            <pre className="bericht">{liste[Math.min(wahl, liste.length - 1)].text}</pre>
          </Karte>
        )}
      </MitDaten>
    </div>
  );
}
