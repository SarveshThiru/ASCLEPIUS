export function fmt(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-IN", { maximumFractionDigits: digits });
}

export function pct(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${(n * 100).toFixed(digits)}%`;
}

export function riskColor(risk: number): string {
  // deep calm teal -> amber -> red
  const stops: [number, [number, number, number]][] = [
    [0.0, [15, 47, 62]],
    [0.18, [14, 83, 80]],
    [0.38, [202, 138, 4]],
    [0.6, [234, 88, 12]],
    [1.0, [225, 29, 72]],
  ];
  const clamped = Math.max(0, Math.min(1, risk));
  for (let i = 0; i < stops.length - 1; i++) {
    const [r0, c0] = stops[i];
    const [r1, c1] = stops[i + 1];
    if (clamped >= r0 && clamped <= r1) {
      const t = (clamped - r0) / (r1 - r0);
      const mix = c0.map((v, k) => Math.round(v + (c1[k] - v) * t));
      return `rgb(${mix[0]},${mix[1]},${mix[2]})`;
    }
  }
  return "rgb(15,47,62)";
}

export function coverColor(cover: number | null | undefined): string {
  if (cover === null || cover === undefined) return "text-slate-400";
  if (cover < 3) return "text-rose-400";
  if (cover < 7) return "text-amber-400";
  if (cover < 10) return "text-yellow-300";
  return "text-emerald-400";
}

export function simTimeLabel(iso: string | null | undefined): string {
  if (!iso) return "--:--";
  const d = new Date(iso + (iso.endsWith("Z") ? "" : "Z"));
  return d.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
}

export function timeAgo(iso: string): string {
  const d = new Date(iso + (iso.endsWith("Z") ? "" : "Z"));
  const s = Math.max(0, (Date.now() - d.getTime()) / 1000);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
