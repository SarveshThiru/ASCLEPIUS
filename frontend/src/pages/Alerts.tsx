import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertTriangle, ArrowDownRight, BedDouble, Biohazard, ShieldAlert, UserRoundCheck, X } from "lucide-react";
import { post, useLive } from "../lib/api";
import { fmt, timeAgo } from "../lib/fmt";
import { EmptyState, LoadingBlock, Panel, SeverityBadge, SkeletonRows } from "../components/ui";

const KIND_META: Record<string, { icon: any; label: string }> = {
  STOCKOUT_RISK: { icon: ShieldAlert, label: "Stock-out risk" },
  SURGE: { icon: AlertTriangle, label: "Demand surge" },
  DISTRICT_RISK: { icon: Biohazard, label: "District stress" },
  ABSENTEEISM: { icon: UserRoundCheck, label: "Absenteeism" },
  BED_SATURATION: { icon: BedDouble, label: "Bed saturation" },
};

export default function Alerts() {
  const [params, setParams] = useSearchParams();
  const [severity, setSeverity] = useState("");
  const [state, setState] = useState("");
  const district = params.get("district") ?? "";
  const [ackedIds, setAckedIds] = useState<Set<number>>(new Set());
  const states = useLive<any>("/states", 120000);
  const allDistricts = useLive<any>(district ? "/districts" : null, 600000);
  const counts = useLive<any>("/alerts?limit=1", 5000);
  const data = useLive<any>(
    `/alerts?limit=150${severity ? `&severity=${severity}` : ""}${state ? `&state=${state}` : ""}${district ? `&district=${district}` : ""}`,
    5000,
  );

  const ack = (id: number) => {
    setAckedIds((s) => new Set(s).add(id));
    post(`/alerts/${id}/ack`).catch(() =>
      setAckedIds((s) => {
        const next = new Set(s);
        next.delete(id);
        return next;
      }),
    );
  };

  const districtName =
    district && allDistricts ? (allDistricts.districts ?? []).find((d: any) => d.id === Number(district))?.name ?? `District ${district}` : null;

  const c = counts?.counts ?? {};
  const tabs = [
    ["", "All"],
    ["CRITICAL", `Critical (${c.CRITICAL ?? 0})`],
    ["HIGH", `High (${c.HIGH ?? 0})`],
    ["MEDIUM", `Watch (${c.MEDIUM ?? 0})`],
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {tabs.map(([val, label]) => (
          <button
            key={val}
            onClick={() => setSeverity(val)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
              severity === val
                ? val === "CRITICAL"
                  ? "border-rose-500/50 bg-rose-500/15 text-rose-200"
                  : "border-cyan-500/40 bg-cyan-500/10 text-cyan-200"
                : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
            }`}
          >
            {label}
          </button>
        ))}
        <select
          value={state}
          onChange={(e) => setState(e.target.value)}
          className="ml-auto rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
        >
          <option value="">All states</option>
          {(states?.states ?? []).map((s: any) => (
            <option key={s.code} value={s.code}>{s.name}</option>
          ))}
        </select>
      </div>

      {districtName && (
        <div className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-semibold text-cyan-200">
          District filter · {districtName}
          <button
            onClick={() => setParams({})}
            className="rounded p-0.5 hover:bg-cyan-500/20"
            aria-label="Clear district filter"
          >
            <X size={13} />
          </button>
        </div>
      )}

      <Panel className="divide-y divide-slate-800/60 p-2">
        {!data && (
          <>
            <table className="w-full">
              <SkeletonRows rows={7} cols={3} />
            </table>
            <LoadingBlock label="Streaming early warnings…" />
          </>
        )}
        {data &&
          (data.items ?? [])
            .filter((a: any) => !ackedIds.has(a.id))
            .map((a: any) => {
            const meta = KIND_META[a.kind] ?? { icon: ShieldAlert, label: a.kind };
            return (
              <div key={a.id} className="flex flex-col gap-2 px-3 py-3 sm:flex-row sm:items-start sm:gap-3">
                <div
                  className={`shrink-0 self-start rounded-lg border p-1.5 ${
                    a.severity === "CRITICAL"
                      ? "border-rose-500/30 bg-rose-500/10 text-rose-300"
                      : a.severity === "HIGH"
                        ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
                        : "border-sky-500/30 bg-sky-500/10 text-sky-300"
                  }`}
                >
                  <meta.icon size={15} />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge severity={a.severity} />
                    <span className="text-[10px] font-bold tracking-wider text-slate-500 uppercase">{meta.label}</span>
                    {a.drug_code && <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-semibold text-slate-300">{a.drug_code}</span>}
                    <span className="num ml-auto text-[10px] text-slate-600">{timeAgo(a.sim_time)}</span>
                  </div>
                  <div className="mt-1 text-sm text-slate-100">{a.message}</div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    {[a.facility_name, a.district, a.facility_type].filter(Boolean).join(" · ") || a.state_code}
                  </div>
                </div>
                <button
                  onClick={() => ack(a.id)}
                  className="shrink-0 self-end rounded-lg border border-slate-700 px-2.5 py-1.5 text-[11px] font-semibold text-slate-400 hover:border-emerald-500/50 hover:text-emerald-300 sm:self-auto"
                >
                  Acknowledge
                </button>
              </div>
            );
          })}
        {data && (data.items ?? []).length === 0 && (
          <EmptyState
            icon={<ArrowDownRight size={18} />}
            title="No open warnings at this severity."
            hint={districtName ? "Try clearing the district filter." : undefined}
          />
        )}
      </Panel>

      <div className="num text-right text-[10px] text-slate-600">
        Showing {fmt((data?.items ?? []).filter((a: any) => !ackedIds.has(a.id)).length)} of{" "}
        {fmt((c.CRITICAL ?? 0) + (c.HIGH ?? 0) + (c.MEDIUM ?? 0))} open warnings
      </div>
    </div>
  );
}
