import { ReactNode } from "react";

export function Panel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`panel ${className}`}>{children}</div>;
}

export function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between">
      <h2 className="text-sm font-semibold tracking-wide text-slate-300 uppercase">{children}</h2>
      {right}
    </div>
  );
}

export function Spinner({ size = 18 }: { size?: number }) {
  return (
    <span
      className="inline-block animate-spin rounded-full border-2 border-slate-700 border-t-cyan-400"
      style={{ width: size, height: size }}
    />
  );
}

export function LoadingBlock({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex h-64 flex-col items-center justify-center gap-3 text-slate-500" data-testid="loading">
      <Spinner size={22} />
      <div className="text-xs">{label}</div>
    </div>
  );
}

export function EmptyState({ icon, title, hint }: { icon?: ReactNode; title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center gap-2 py-14 text-center text-slate-500">
      {icon}
      <div className="text-xs font-medium text-slate-400">{title}</div>
      {hint && <div className="max-w-sm text-[11px] text-slate-600">{hint}</div>}
    </div>
  );
}

/** Shimmering placeholder rows for tables while their first payload is in flight. */
export function SkeletonRows({ rows = 6, cols = 5 }: { rows?: number; cols?: number }) {
  return (
    <tbody aria-hidden>
      {Array.from({ length: rows }).map((_, r) => (
        <tr key={r} className="border-b border-slate-800/40">
          {Array.from({ length: cols }).map((_, c) => (
            <td key={c} className="px-2 py-2.5">
              <div
                className="h-3 animate-pulse rounded bg-slate-800/80"
                style={{ width: `${55 + ((r * 7 + c * 13) % 40)}%` }}
              />
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  );
}

export function KpiCard({
  label,
  value,
  sub,
  accent = "cyan",
  icon,
}: {
  label: string;
  value: string;
  sub?: string;
  accent?: "cyan" | "rose" | "amber" | "emerald" | "violet";
  icon?: ReactNode;
}) {
  const accents: Record<string, string> = {
    cyan: "text-cyan-300",
    rose: "text-rose-400",
    amber: "text-amber-300",
    emerald: "text-emerald-300",
    violet: "text-violet-300",
  };
  return (
    <Panel className="panel-hover flex items-center gap-3 px-4 py-3 transition-colors">
      {icon && <div className={`rounded-lg bg-slate-800/70 p-2 ${accents[accent]}`}>{icon}</div>}
      <div className="min-w-0">
        <div className="truncate text-[11px] font-medium tracking-wide text-slate-400 uppercase">{label}</div>
        <div className={`num text-xl leading-tight font-semibold ${accents[accent]}`}>{value}</div>
        {sub && <div className="num truncate text-[11px] text-slate-500">{sub}</div>}
      </div>
    </Panel>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  const map: Record<string, string> = {
    CRITICAL: "bg-rose-500/15 text-rose-300 border-rose-500/40",
    HIGH: "bg-amber-500/15 text-amber-300 border-amber-500/40",
    MEDIUM: "bg-sky-500/15 text-sky-300 border-sky-500/40",
  };
  return (
    <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-bold tracking-wider ${map[severity] ?? "bg-slate-700/30 text-slate-300 border-slate-600"}`}>
      {severity}
    </span>
  );
}

export function RiskBar({ risk }: { risk: number }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
      <div
        className="h-full rounded-full bg-gradient-to-r from-emerald-500 via-amber-400 to-rose-500"
        style={{ width: `${Math.min(100, Math.max(3, risk * 100))}%` }}
      />
    </div>
  );
}
