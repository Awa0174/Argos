import type { Zahl } from "./typen";

/** 0.0534 -> "5,34 %" */
export function prozent(x: Zahl | undefined, stellen = 1): string {
  if (x === null || x === undefined) return "–";
  const wert = Math.abs(x * 100) < 0.5 * 10 ** -stellen ? 0 : x * 100;    // kein "-0,00 %"
  return wert.toLocaleString("de-DE", { minimumFractionDigits: stellen, maximumFractionDigits: stellen }) + " %";
}

/** 1.2345 -> "1,23" */
export function zahl(x: Zahl | undefined, stellen = 2): string {
  if (x === null || x === undefined) return "–";
  return x.toLocaleString("de-DE", { minimumFractionDigits: stellen, maximumFractionDigits: stellen });
}

/** 10000 -> "10.000" */
export function geld(x: Zahl | undefined): string {
  if (x === null || x === undefined) return "–";
  return x.toLocaleString("de-DE", { maximumFractionDigits: 0 });
}

/** "2021-03-05" -> "05.03.21" (kurz fuer die x-Achse) */
export function datumKurz(d: string): string {
  return `${d.slice(8, 10)}.${d.slice(5, 7)}.${d.slice(2, 4)}`;
}

/** "2026-11-29T23:17:49+00:00" -> "30.11.2026, 00:17" (in der Zeit dieses Rechners) */
export function zeitpunkt(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** "2026-11-27" -> "27.11.2026" */
export function tag(d: string | null | undefined): string {
  if (!d) return "–";
  const [j, m, t] = d.slice(0, 10).split("-");
  return t && m && j ? `${t}.${m}.${j}` : d;
}
