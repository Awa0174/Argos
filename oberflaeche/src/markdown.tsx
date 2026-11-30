// Ein sehr kleiner Markdown-Leser fuer die Studienberichte und den Ideenkatalog.
// Kann: Ueberschriften, Absaetze, Listen, Tabellen, **fett**, `code` und [Links](...).
// Mehr braucht es nicht. So kommt keine weitere Bibliothek dazu.
import type { ReactNode } from "react";

function inline(text: string): ReactNode[] {
  const teile: ReactNode[] = [];
  const muster = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;
  let rest = 0;
  let treffer: RegExpExecArray | null;
  let n = 0;
  while ((treffer = muster.exec(text))) {
    if (treffer.index > rest) teile.push(text.slice(rest, treffer.index));
    const t = treffer[0];
    if (t.startsWith("**")) teile.push(<strong key={n++}>{t.slice(2, -2)}</strong>);
    else if (t.startsWith("`")) teile.push(<code key={n++}>{t.slice(1, -1)}</code>);
    else {
      const m = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(t)!;
      const sicher = /^https?:\/\//.test(m[2]);      // nur echte Webadressen werden klickbar
      teile.push(sicher ? <a key={n++} href={m[2]} target="_blank" rel="noreferrer">{m[1]}</a> : m[1]);
    }
    rest = treffer.index + t.length;
  }
  if (rest < text.length) teile.push(text.slice(rest));
  return teile;
}

function zellen(zeile: string): string[] {
  return zeile.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((z) => z.trim());
}

export function Markdown(props: { text: string }) {
  const zeilen = props.text.split(/\r?\n/);
  const bloecke: ReactNode[] = [];
  let i = 0;
  let k = 0;
  while (i < zeilen.length) {
    const z = zeilen[i];
    if (!z.trim()) { i++; continue; }
    const kopf = /^(#{1,4})\s+(.*)$/.exec(z);
    if (kopf) {
      const stufe = Math.min(kopf[1].length + 2, 6);
      const Tag = `h${stufe}` as "h3" | "h4" | "h5" | "h6";
      bloecke.push(<Tag key={k++} className="md-kopf">{inline(kopf[2])}</Tag>);
      i++;
      continue;
    }
    if (z.trim().startsWith("|")) {
      const tabelle: string[] = [];
      while (i < zeilen.length && zeilen[i].trim().startsWith("|")) tabelle.push(zeilen[i++]);
      const [titel, , ...rumpf] = tabelle;
      bloecke.push(
        <div className="scroll" key={k++}>
          <table>
            <thead><tr>{zellen(titel).map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
            <tbody>
              {rumpf.map((r, j) => <tr key={j}>{zellen(r).map((c, m) => <td key={m}>{inline(c)}</td>)}</tr>)}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(z)) {
      const nummeriert = /^\s*\d+\./.test(z);
      const punkte: string[] = [];
      while (i < zeilen.length && zeilen[i].trim()) {
        if (/^\s*([-*]|\d+\.)\s+/.test(zeilen[i])) punkte.push(zeilen[i].replace(/^\s*([-*]|\d+\.)\s+/, ""));
        else punkte[punkte.length - 1] += " " + zeilen[i].trim();   // Fortsetzung des Punktes
        i++;
      }
      const Liste = nummeriert ? "ol" : "ul";
      bloecke.push(<Liste key={k++}>{punkte.map((p, j) => <li key={j}>{inline(p)}</li>)}</Liste>);
      continue;
    }
    if (/^-{3,}$/.test(z.trim())) { bloecke.push(<hr key={k++} />); i++; continue; }
    const absatz: string[] = [];
    while (i < zeilen.length && zeilen[i].trim() && !/^(#{1,4}\s|\||\s*([-*]|\d+\.)\s)/.test(zeilen[i])) {
      absatz.push(zeilen[i++].trim());
    }
    if (!absatz.length) absatz.push(zeilen[i++].trim());   // Sicherheitsnetz: nie haengen bleiben
    bloecke.push(<p key={k++}>{inline(absatz.join(" "))}</p>);
  }
  return <div className="md">{bloecke}</div>;
}
