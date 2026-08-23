import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity, AlertTriangle, ArrowLeftRight, BedDouble, Building2, Check, MapPin, ShieldAlert, UserRound,
} from "lucide-react";
import { post, useLive } from "../lib/api";
import { fmt, pct } from "../lib/fmt";
import IndiaMap from "../components/IndiaMap";
import { KpiCard, LoadingBlock, Panel, RiskBar, SectionTitle, SeverityBadge } from "../components/ui";

export default function Overview() {
  const overview = useLive<any>("/overview", 5000);
  const mapData = useLive<any>("/map/districts", 6000);
  const states = useLive<any>("/states", 8000);
  const drugs = useLive<any>("/drugs", 10000);
  const alerts = useLive<any>("/alerts?limit=12", 4000);
  const [acked, setAcked] = useState<Set<number>>(new Set());
  const navigate = useNavigate();

  const worstStates = useMemo(
    () => (states?.states ?? []).filter((s: any) => s.risk !== undefined).slice(0, 10),
    [states],
  );
  const shortageDrugs = useMemo(
    () => [...(drugs?.drugs ?? [])].sort((a: any, b: any) => b.at_risk - a.at_risk).slice(0, 8),
    [drugs],
  );
  const maxShort = Math.max(1, ...(shortageDrugs.map((d: any) => d.at_risk) ?? [1]));

  return (
    <div className="space-y-5">
      {/* KPI row */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <KpiCard label="Facilities reporting" value={fmt(overview?.facilities_reporting)} sub={`${fmt(overview?.districts)} districts · ${fmt(overview?.states)} states`} icon={<Building2 size={18} />} />
        <KpiCard label="Bed occupancy" value={pct(overview?.bed_occupancy, 1)} accent="violet" icon={<BedDouble size={18} />} />
        <KpiCard label="Staff attendance" value={pct(overview?.attendance, 1)} accent="emerald" icon={<UserRound size={18} />} />
        <KpiCard
          label="Open warnings"
          value={fmt((overview?.open_alerts?.CRITICAL ?? 0) + (overview?.open_alerts?.HIGH ?? 0))}
          sub={`${fmt(overview?.open_alerts?.MEDIUM ?? 0)} watch-level`}
          accent={((overview?.open_alerts?.CRITICAL ?? 0) > 0) ? "rose" : "amber"}
          icon={<ShieldAlert size={18} />}
        />
        <KpiCard label="Districts at risk" value={`${fmt(overview?.districts_at_risk)}/${fmt(overview?.districts)}`} accent="amber" icon={<MapPin size={18} />} />
        <KpiCard label="Transfers executed" value={fmt(overview?.transfers_executed)} accent="cyan" icon={<ArrowLeftRight size={18} />} />
      </div>

      {/* map + right rail */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Panel className="relative col-span-1 overflow-hidden p-4 xl:col-span-2">
          <SectionTitle
            right={
              <div className="flex items-center gap-2 text-[10px] text-slate-500">
                <span className="inline-block h-2 w-2 rounded-sm bg-[#0f3f3e]" /> calm
                <span className="inline-block h-2 w-2 rounded-sm bg-amber-500" /> stress
                <span className="inline-block h-2 w-2 rounded-sm bg-rose-500" /> critical
                <span className="ml-2 inline-flex items-center gap-1 text-rose-400"><span className="h-1.5 w-1.5 rounded-full bg-rose-500" /> outbreak</span>
              </div>
            }
          >
            National supply-risk choropleth
          </SectionTitle>
          {!mapData ? (
            <LoadingBlock label="Rendering national choropleth…" />
          ) : (
            <>
              <IndiaMap
                districts={mapData.districts}
                outbreaks={mapData.outbreaks}
                onSelectDistrict={(d) => navigate(`/facilities?district=${d.id}`)}
                onSelectOutbreak={(o) => navigate(`/alerts?district=${o.district_id}`)}
              />
              <div className="mt-1 text-center text-[11px] text-slate-500">
                Click a district to inspect its facilities · click a pulsing outbreak to see its warnings
              </div>
            </>
          )}
        </Panel>

        <div className="col-span-1 space-y-4">
          <Panel className="p-4">
            <SectionTitle
              right={<span className="live-dot text-[10px] font-bold tracking-widest text-emerald-300">STREAMING</span>}
            >
              Live early warnings
            </SectionTitle>
            <div className="max-h-[330px] space-y-2 overflow-y-auto pr-1">
              {(alerts?.items ?? []).filter((a: any) => !acked.has(a.id)).map((a: any) => (
                <div
                  key={a.id}
                  className="group block w-full cursor-pointer rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2 hover:border-slate-600"
                  onClick={() => navigate("/alerts")}
                >
                  <div className="flex items-center justify-between gap-2">
                    <SeverityBadge severity={a.severity} />
                    <span className="num text-[10px] text-slate-500">{a.district ?? ""}{a.drug_code ? ` · ${a.drug_code}` : ""}</span>
                  </div>
                  <div className="mt-1 line-clamp-2 text-xs text-slate-200">{a.message}</div>
                  <div className="mt-0.5 flex items-center justify-between">
                    <span className="text-[10px] text-slate-500">{a.facility_name ?? a.state_code}</span>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setAcked((s) => new Set(s).add(a.id));
                        post(`/alerts/${a.id}/ack`).catch(() => setAcked((s) => {
                          const next = new Set(s);
                          next.delete(a.id);
                          return next;
                        }));
                      }}
                      title="Acknowledge"
                      className="flex items-center gap-1 rounded border border-slate-700 px-1.5 py-0.5 text-[9px] font-bold tracking-wider text-slate-500 uppercase opacity-0 transition-opacity group-hover:opacity-100 hover:border-emerald-500/50 hover:text-emerald-300 max-lg:opacity-100"
                    >
                      <Check size={10} /> Ack
                    </button>
                  </div>
                </div>
              ))}
              {alerts && (alerts?.items ?? []).filter((a: any) => !acked.has(a.id)).length === 0 && (
                <div className="py-8 text-center text-xs text-slate-500">No open warnings — all clear.</div>
              )}
              {!alerts && <div className="py-8 text-center text-xs text-slate-500">Connecting…</div>}
            </div>
          </Panel>

          <Panel className="p-4">
            <SectionTitle>Active outbreaks</SectionTitle>
            {(overview?.outbreaks ?? []).length === 0 && (
              <div className="text-xs text-slate-500">No active outbreak clusters.</div>
            )}
            <div className="space-y-2">
              {(overview?.outbreaks ?? []).slice(0, 5).map((o: any, i: number) => (
                <div key={i} className="flex items-center gap-3 rounded-lg border border-rose-500/25 bg-rose-500/5 px-3 py-2">
                  <AlertTriangle size={15} className="shrink-0 text-rose-400" />
                  <div className="min-w-0">
                    <div className="truncate text-xs font-medium text-rose-200">{o.label}</div>
                    <div className="text-[11px] text-slate-400">{o.district} · intensity {(o.intensity * 100).toFixed(0)}%</div>
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>

      {/* state table + drug shortages */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Panel className="col-span-1 overflow-hidden p-4 xl:col-span-2">
          <SectionTitle right={<Activity size={14} className="text-slate-500" />}>State risk ranking</SectionTitle>
          {!states ? (
            <LoadingBlock />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-xs">
            <thead className="text-[10px] tracking-wider text-slate-500 uppercase">
              <tr className="border-b border-slate-800">
                <th className="py-2 pr-2">#</th>
                <th className="py-2 pr-2">State</th>
                <th className="py-2 pr-2">Risk</th>
                <th className="py-2 pr-2 text-right">Facilities</th>
                <th className="py-2 pr-2 text-right">Beds occ.</th>
                <th className="py-2 pr-2 text-right">Attendance</th>
                <th className="py-2 pr-2 text-right">Warnings</th>
              </tr>
            </thead>
            <tbody>
              {worstStates.map((s: any, i: number) => (
                <tr key={s.state_code} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                  <td className="num py-2 pr-2 text-slate-500">{i + 1}</td>
                  <td className="py-2 pr-2 font-medium text-slate-200">{s.name ?? s.state_code}</td>
                  <td className="w-32 py-2 pr-2"><RiskBar risk={s.risk ?? 0} /></td>
                  <td className="num py-2 pr-2 text-right">{fmt(s.facilities)}</td>
                  <td className={`num py-2 pr-2 text-right ${(s.bed_occupancy ?? 0) > 0.85 ? "text-amber-300" : ""}`}>{pct(s.bed_occupancy)}</td>
                  <td className={`num py-2 pr-2 text-right ${(s.attendance ?? 1) < 0.82 ? "text-amber-300" : ""}`}>{pct(s.attendance)}</td>
                  <td className="num py-2 pr-2 text-right">
                    {(s.alerts?.CRITICAL ?? 0) > 0 && <span className="mr-1 rounded bg-rose-500/20 px-1 text-rose-300">{s.alerts.CRITICAL}</span>}
                    {(s.alerts?.HIGH ?? 0) > 0 && <span className="rounded bg-amber-500/20 px-1 text-amber-300">{s.alerts.HIGH}</span>}
                    {!(s.alerts?.CRITICAL) && !(s.alerts?.HIGH) && <span className="text-slate-600">—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
            </div>
          )}
        </Panel>

        <Panel className="col-span-1 p-4">
          <SectionTitle>Stock pressure by drug</SectionTitle>
          <div className="space-y-2.5">
            {shortageDrugs.map((d: any) => (
              <div key={d.code}>
                <div className="mb-0.5 flex items-baseline justify-between text-[11px]">
                  <span className="text-slate-300">{d.name}</span>
                  <span className="num text-slate-500">{fmt(d.at_risk)} at risk · avg cover {d.avg_cover_days ?? "—"}d</span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                  <div className="h-full rounded-full bg-gradient-to-r from-amber-400 to-rose-500" style={{ width: `${(d.at_risk / maxShort) * 100}%` }} />
                </div>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
