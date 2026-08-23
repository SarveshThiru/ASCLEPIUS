import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BedDouble, Search, UserRound } from "lucide-react";
import { getJson, post, useLive } from "../lib/api";
import { coverColor, fmt, pct } from "../lib/fmt";
import { LoadingBlock, Panel, SectionTitle, SeverityBadge, SkeletonRows } from "../components/ui";

const PAGE_SIZE = 25;

export default function Facilities() {
  const [params] = useSearchParams();
  const [state, setState] = useState(params.get("state") ?? "");
  const [district, setDistrict] = useState(params.get("district") ?? "");
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const [riskyOnly, setRiskyOnly] = useState(false);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);

  // if navigated with ?district=..., load its state too
  const districtsMeta = useLive<any>(`/states`, 60000);
  const districtList = useLive<any>(state ? `/districts?state=${state}` : null, 600000);

  useEffect(() => {
    const dParam = params.get("district");
    if (dParam) {
      setDistrict(dParam);
      getJson("/districts").then((j: any) => {
        const d = (j.districts ?? []).find((x: any) => x.id === Number(dParam));
        if (d) setState(d.state_code);
      }).catch(() => {});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const query = useMemo(() => {
    const p = new URLSearchParams();
    if (state) p.set("state", state);
    if (district) p.set("district", district);
    if (type) p.set("type", type);
    if (q) p.set("q", q);
    if (riskyOnly) p.set("risky_only", "true");
    p.set("limit", String(PAGE_SIZE));
    p.set("offset", String(offset));
    return p.toString();
  }, [state, district, type, q, riskyOnly, offset]);

  const data = useLive<any>(`/facilities?${query}`, riskyOnly || q || district ? 8000 : 12000);

  return (
    <div className="flex h-full gap-4">
      <Panel className="flex min-w-0 flex-1 flex-col p-4">
        <SectionTitle
          right={<span className="num text-xs text-slate-500">{fmt(data?.total)} facilities</span>}
        >
          Facility network
        </SectionTitle>

        <div className="mb-3 flex flex-wrap items-center gap-2">
          <select
            value={state}
            onChange={(e) => { setState(e.target.value); setDistrict(""); setOffset(0); }}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All states</option>
            {(districtsMeta?.states ?? []).map((s: any) => (
              <option key={s.code} value={s.code}>{s.name}</option>
            ))}
          </select>
          <select
            value={district}
            onChange={(e) => { setDistrict(e.target.value); setOffset(0); }}
            disabled={!state}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 disabled:opacity-40"
          >
            <option value="">All districts</option>
            {(districtList?.districts ?? []).map((d: any) => (
              <option key={d.id} value={d.id}>{d.name}</option>
            ))}
          </select>
          <select
            value={type}
            onChange={(e) => { setType(e.target.value); setOffset(0); }}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All types</option>
            <option value="PHC">PHC</option>
            <option value="CHC">CHC</option>
            <option value="DH">District Hospital</option>
          </select>
          <div className="relative">
            <Search size={13} className="absolute top-1/2 left-2.5 -translate-y-1/2 text-slate-500" />
            <input
              value={q}
              onChange={(e) => { setQ(e.target.value); setOffset(0); }}
              placeholder="Search facility / district…"
              className="w-52 rounded-lg border border-slate-700 bg-slate-900 py-1.5 pr-2 pl-7 text-xs text-slate-200 placeholder:text-slate-600"
            />
          </div>
          <label className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300">
            <input type="checkbox" checked={riskyOnly} onChange={(e) => { setRiskyOnly(e.target.checked); setOffset(0); }} className="accent-cyan-500" />
            At-risk only
          </label>
          <div className="ml-auto flex items-center gap-1 text-xs">
            <button
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              className="rounded border border-slate-700 px-2 py-1 text-slate-300 disabled:opacity-30"
            >
              Prev
            </button>
            <button
              disabled={offset + PAGE_SIZE >= (data?.total ?? 0)}
              onClick={() => setOffset(offset + PAGE_SIZE)}
              className="rounded border border-slate-700 px-2 py-1 text-slate-300 disabled:opacity-30"
            >
              Next
            </button>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-auto">
          {!data ? (
            <table className="w-full">
              <thead className="text-[10px] tracking-wider text-slate-500 uppercase">
                <tr className="border-b border-slate-800">
                  {["Facility", "Type", "District", "Beds occ.", "Attendance", "Worst stock"].map((h) => (
                    <th key={h} className="py-2 pr-3">{h}</th>
                  ))}
                </tr>
              </thead>
              <SkeletonRows rows={9} cols={6} />
            </table>
          ) : (data?.items ?? []).length === 0 ? (
            <div className="flex flex-col items-center gap-2 py-16 text-slate-500">
              <Search size={18} />
              <div className="text-xs">No facilities match these filters.</div>
            </div>
          ) : (
            <table className="w-full min-w-[620px] text-left text-xs">
            <thead className="sticky top-0 bg-slate-950/90 text-[10px] tracking-wider text-slate-500 uppercase backdrop-blur">
              <tr className="border-b border-slate-800">
                <th className="py-2 pr-3">Facility</th>
                <th className="py-2 pr-3">Type</th>
                <th className="py-2 pr-3">District</th>
                <th className="py-2 pr-3 text-right">Beds occ.</th>
                <th className="py-2 pr-3 text-right">Attendance</th>
                <th className="py-2 pr-3">Worst stock</th>
                <th className="py-2"></th>
              </tr>
            </thead>
            <tbody>
              {(data?.items ?? []).map((f: any) => {
                const atRisk = f.worst_cover !== undefined;
                return (
                  <tr
                    key={f.id}
                    onClick={() => setSelected(f.id)}
                    className={`cursor-pointer border-b border-slate-800/50 hover:bg-slate-800/40 ${selected === f.id ? "bg-cyan-500/5" : ""}`}
                  >
                    <td className="py-2 pr-3 font-medium text-slate-200">{f.name}</td>
                    <td className="py-2 pr-3"><TypeChip type={f.type} /></td>
                    <td className="py-2 pr-3 text-slate-400">{f.district}</td>
                    <td className={`num py-2 pr-3 text-right ${(f.bed_occupancy ?? 0) > 0.9 ? "text-rose-300" : (f.bed_occupancy ?? 0) > 0.8 ? "text-amber-300" : ""}`}>{pct(f.bed_occupancy)}</td>
                    <td className={`num py-2 pr-3 text-right ${(f.attendance ?? 1) < 0.75 ? "text-amber-300" : ""}`}>{pct(f.attendance)}</td>
                    <td className={`py-2 pr-3 ${atRisk ? "text-rose-300" : "text-slate-500"}`}>
                      {atRisk ? `${f.worst_drug} · ${Number(f.worst_cover).toFixed(1)}d` : "OK"}
                    </td>
                    <td className="py-2 text-right text-[10px] text-cyan-400">{atRisk ? "inspect →" : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          )}
        </div>
      </Panel>

      {selected && <FacilityDrawer fid={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}

function TypeChip({ type }: { type: string }) {
  const map: Record<string, string> = {
    PHC: "bg-emerald-500/10 text-emerald-300 border-emerald-500/30",
    CHC: "bg-sky-500/10 text-sky-300 border-sky-500/30",
    DH: "bg-violet-500/10 text-violet-300 border-violet-500/30",
  };
  return <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${map[type] ?? ""}`}>{type}</span>;
}

function FacilityDrawer({ fid, onClose }: { fid: number; onClose: () => void }) {
  const detail = useLive<any>(`/facilities/${fid}`, 6000);
  const [drug, setDrug] = useState<string>("ORS");
  const [ackedIds, setAckedIds] = useState<Set<number>>(new Set());
  const series = useLive<any>(drug ? `/facilities/${fid}/series/${drug}` : null, 15000);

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

  const chartData = useMemo(() => {
    if (!series) return [];
    const rows = [];
    for (let i = 0; i < series.history.values.length; i++) {
      rows.push({ date: series.history.dates[i].slice(5), actual: series.history.values[i], forecast: null as any });
    }
    // stitch forecast onto the tail
    rows.push({ date: "+1", actual: null as any, forecast: series.forecast.values[0] });
    for (let i = 1; i < series.forecast.values.length; i++) {
      rows.push({ date: `+${i + 1}`, actual: null as any, forecast: series.forecast.values[i] });
    }
    return rows.slice(-45);
  }, [series]);

  return (
    <div className="flex w-full shrink-0 flex-col overflow-hidden p-4 max-lg:fixed max-lg:inset-0 max-lg:z-40 max-lg:bg-[#0b1220] lg:w-[430px]">
      <div className="flex items-start justify-between">
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold text-slate-100">{detail?.name ?? "…"}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {detail?.type} · {detail?.district}, {detail?.state_name} · covers {fmt(detail?.population_covered)} people
          </div>
        </div>
        <button onClick={onClose} className="ml-2 shrink-0 rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-400 hover:text-white">
          Close
        </button>
      </div>

      {!detail ? (
        <LoadingBlock label="Pulling facility ledger…" />
      ) : (
        <>
          <div className="mt-3 grid grid-cols-3 gap-2">
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2">
          <div className="flex items-center gap-1.5 text-[10px] tracking-wide text-slate-500 uppercase"><BedDouble size={11} /> Beds</div>
          <div className="num text-sm font-semibold text-slate-100">
            {fmt(detail?.beds_occupied)}/{fmt(detail?.beds_total)}
          </div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2">
          <div className="flex items-center gap-1.5 text-[10px] tracking-wide text-slate-500 uppercase"><UserRound size={11} /> Staff</div>
          <div className="num text-sm font-semibold text-slate-100">{pct(detail?.attendance)}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2">
          <div className="text-[10px] tracking-wide text-slate-500 uppercase">Doctors/Nurses</div>
          <div className="num text-sm font-semibold text-slate-100">
            {fmt(detail?.doctors_present)}/{fmt(detail?.doctors_sanctioned)} · {fmt(detail?.nurses_present)}/{fmt(detail?.nurses_sanctioned)}
          </div>
        </div>
      </div>

      {(detail?.open_alerts ?? []).filter((a: any) => !ackedIds.has(a.id)).length > 0 && (
        <div className="mt-3 space-y-1.5">
          {detail.open_alerts.filter((a: any) => !ackedIds.has(a.id)).map((a: any) => (
            <div key={a.id} className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/60 px-2.5 py-1.5">
              <SeverityBadge severity={a.severity} />
              <span className="truncate text-[11px] text-slate-300">{a.message}</span>
              <button onClick={() => ack(a.id)} className="ml-auto shrink-0 text-[10px] text-cyan-400 hover:text-cyan-300">ACK</button>
            </div>
          ))}
        </div>
      )}

      <div className="mt-4">
        <SectionTitle>Medicine stock & forecast</SectionTitle>
        <table className="w-full text-left text-[11px]">
          <thead className="text-[9px] tracking-wider text-slate-500 uppercase">
            <tr className="border-b border-slate-800">
              <th className="py-1.5 pr-2">Drug</th>
              <th className="py-1.5 pr-2 text-right">On hand</th>
              <th className="py-1.5 pr-2 text-right">Cover</th>
              <th className="py-1.5 pr-2 text-right">Trend</th>
              <th className="py-1.5 text-right">In transit</th>
            </tr>
          </thead>
          <tbody>
            {(detail?.stock ?? []).map((s: any) => (
              <tr
                key={s.drug_code}
                onClick={() => setDrug(s.drug_code)}
                className={`cursor-pointer border-b border-slate-800/50 hover:bg-slate-800/40 ${drug === s.drug_code ? "bg-cyan-500/5" : ""}`}
              >
                <td className="py-1.5 pr-2 font-medium text-slate-300">{s.drug_name}</td>
                <td className={`num py-1.5 pr-2 text-right ${s.on_hand === 0 ? "font-bold text-rose-400" : "text-slate-300"}`}>{fmt(s.on_hand)}</td>
                <td className={`num py-1.5 pr-2 text-right font-semibold ${coverColor(s.cover)}`}>
                  {s.cover !== null ? `${Number(s.cover).toFixed(1)}d` : "—"}
                  {s.surge && <span className="ml-1 rounded bg-amber-500/20 px-1 text-[9px] text-amber-300">SURGE</span>}
                </td>
                <td className="num py-1.5 pr-2 text-right text-slate-500">{s.trend ? `${s.trend > 1 ? "+" : ""}${((s.trend - 1) * 100).toFixed(0)}%` : "—"}</td>
                <td className="num py-1.5 text-right text-sky-300">{s.in_transit > 0 ? `+${fmt(s.in_transit)}` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-4 min-h-[170px] flex-1">
        <div className="mb-1 text-[10px] tracking-wider text-slate-500 uppercase">Demand history & 14-day forecast · {drug}</div>
        <ResponsiveContainer width="100%" height={185}>
          <AreaChart data={chartData} margin={{ top: 4, right: 6, left: -18, bottom: 0 }}>
            <defs>
              <linearGradient id="gActual" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.35} />
                <stop offset="100%" stopColor="#22d3ee" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="gFc" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#f43f5e" stopOpacity={0.3} />
                <stop offset="100%" stopColor="#f43f5e" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 9 }} interval={8} tickLine={false} axisLine={{ stroke: "#334155" }} />
            <YAxis tick={{ fill: "#64748b", fontSize: 9 }} tickLine={false} axisLine={false} width={38} />
            <Tooltip contentStyle={{ background: "#0b1220", border: "1px solid #334155", borderRadius: 8, fontSize: 11 }} labelStyle={{ color: "#94a3b8" }} />
            <Area type="monotone" dataKey="actual" stroke="#22d3ee" strokeWidth={1.6} fill="url(#gActual)" name="consumed/day" connectNulls={false} />
            <Area type="monotone" dataKey="forecast" stroke="#fb7185" strokeWidth={1.6} strokeDasharray="4 3" fill="url(#gFc)" name="forecast/day" connectNulls={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
        </>
      )}
    </div>
  );
}
