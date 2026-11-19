import type { Zahl } from "./typen";

/** 0.0534 -> "5,34 %" */
export function prozent(x: Zahl | undefined, stellen = 1): string {
  if (x === null || x === undefined) return "–";
  return (x * 100).toLocaleString("de-DE", { minimumFractionDigits: stellen, maximumFractionDigits: stellen }) + " %";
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

/** "2021-03-05" -> "03/21" (kurz fuer die x-Achse) */
export function datumKurz(d: string): string {
  return `${d.slice(5, 7)}/${d.slice(2, 4)}`;
}
