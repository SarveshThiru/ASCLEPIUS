import { useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { Lock, Network, Play, Server, ShieldCheck, TrendingDown } from "lucide-react";
import { post, useLive } from "../lib/api";
import { fmt } from "../lib/fmt";
import { KpiCard, Panel, SectionTitle } from "../components/ui";

export default function Federation() {
  const status = useLive<any>("/federation/status", 8000);
  const [rounds, setRounds] = useState(5);
  const [busy, setBusy] = useState(false);
  const [lastRun, setLastRun] = useState<any>(null);

  const run = async () => {
    setBusy(true);
    try {
      const r = await post("/federation/run", { rounds });
      setLastRun(r);
    } finally {
      setBusy(false);
    }
  };

  const roundsData = (status?.recent_rounds ?? []).map((r: any) => ({
    round: r.round,
    "Global model": r.global_mae,
    "Avg local": r.mean_local_mae,
    "Worst local": r.worst_local_mae,
  }));

  const perState = [...(status?.per_state ?? [])]
    .map((s: any) => ({
      ...s,
      gain_pct: Math.max(0, ((s.local_mae - s.global_mae) / s.local_mae) * 100),
    }))
    .sort((a, b) => b.gain_pct - a.gain_pct)
    .slice(0, 14);

  return (
    <div className="space-y-4">
      {/* explainer */}
      <Panel className="flex flex-wrap items-center gap-4 p-4">
        <div className="rounded-xl bg-gradient-to-br from-cyan-500/20 to-violet-500/20 p-2.5 text-cyan-300">
          <Network size={22} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-slate-100">Federated demand modelling across states</div>
          <div className="mt-0.5 max-w-3xl text-[11px] leading-relaxed text-slate-500">
            Each state node trains a next-week demand model on its own records. Only weight updates travel to the
            coordinator, where they are averaged sample-weighted (<span className="text-slate-300">FedAvg</span>).
            Data-scarce states inherit the collective signal — no raw health records ever leave state boundaries.
          </div>
        </div>
        <div className="flex items-center gap-2">
          <label className="text-xs text-slate-400">Rounds</label>
          <input
            type="number"
            min={1}
            max={20}
            value={rounds}
            onChange={(e) => setRounds(Math.max(1, Math.min(20, Number(e.target.value) || 1)))}
            className="num w-16 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-sm text-slate-200"
          />
          <button
            onClick={run}
            disabled={busy}
            className="flex items-center gap-1.5 rounded-lg bg-violet-500/90 px-4 py-2 text-xs font-bold text-white hover:bg-violet-400 disabled:opacity-50"
          >
            <Play size={13} /> {busy ? "Training…" : "Train federation"}
          </button>
        </div>
      </Panel>

      {busy && (
        <div className="flex items-center gap-2 rounded-xl border border-violet-500/30 bg-violet-500/10 px-4 py-2 text-xs text-violet-200">
          <Server size={13} className="animate-pulse" /> State nodes training locally · coordinator aggregating weight updates…
        </div>
      )}

      {/* result banner */}
      {lastRun && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <KpiCard label="Small-state MAE gain" value={`${fmt(lastRun.improvement_pct_small_states, 1)}%`} accent="emerald" icon={<TrendingDown size={18} />} sub="vs local-only models" />
          <KpiCard label="Large-state gain" value={`${fmt(lastRun.improvement_pct_large_states, 1)}%`} accent="cyan" icon={<TrendingDown size={18} />} sub="already data-rich" />
          <KpiCard label="Rounds completed" value={fmt(lastRun.rounds_run)} accent="violet" icon={<Network size={18} />} sub={`total ${fmt(status?.rounds_completed)}`} />
          <KpiCard
            label="Top improver"
            value={`${lastRun.top_improved?.[0]?.state ?? "—"} +${fmt(lastRun.top_improved?.[0]?.gain_pct ?? 0, 1)}%`}
            accent="emerald"
            icon={<ShieldCheck size={18} />}
          />
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        {/* convergence */}
        <Panel className="col-span-1 p-4 xl:col-span-2">
          <SectionTitle right={<span className="text-[10px] text-slate-500">MAE on held-out local test sets (lower is better)</span>}>
            Global model convergence
          </SectionTitle>
          {roundsData.length === 0 ? (
            <div className="flex h-56 flex-col items-center justify-center gap-2 text-slate-500">
              <Network size={20} />
              <div className="text-xs">No rounds yet — hit “Train federation”.</div>
            </div>
          ) : (
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={roundsData} margin={{ top: 6, right: 12, left: -14, bottom: 0 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="round" tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={{ stroke: "#334155" }} />
                <YAxis tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} domain={["auto", "auto"]} />
                <Tooltip contentStyle={{ background: "#0b1220", border: "1px solid #334155", borderRadius: 8, fontSize: 11 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="Avg local" stroke="#f59e0b" strokeWidth={1.8} dot={false} strokeDasharray="4 3" />
                <Line type="monotone" dataKey="Worst local" stroke="#fb7185" strokeWidth={1.4} dot={false} strokeDasharray="2 4" />
                <Line type="monotone" dataKey="Global model" stroke="#34d399" strokeWidth={2.4} dot={{ r: 2 }} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </Panel>

        {/* privacy card */}
        <Panel className="p-4">
          <SectionTitle right={<Lock size={14} className="text-emerald-300" />}>Privacy guarantees</SectionTitle>
          <div className="space-y-3 text-xs">
            <div className="flex items-start gap-3 rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2.5">
              <ShieldCheck size={15} className="mt-0.5 shrink-0 text-emerald-300" />
              <div>
                <div className="font-semibold text-slate-200">Raw rows never move</div>
                <div className="text-slate-500">Patient-level & facility-level records stay inside each state node.</div>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2.5">
              <Network size={15} className="mt-0.5 shrink-0 text-cyan-300" />
              <div>
                <div className="font-semibold text-slate-200">Shared payload</div>
                <div className="num text-slate-500">{status?.privacy?.shared_payload ?? "—"}</div>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2.5">
              <Lock size={15} className="mt-0.5 shrink-0 text-violet-300" />
              <div>
                <div className="font-semibold text-slate-200">Residency</div>
                <div className="text-slate-500">{status?.privacy?.residency ?? "—"}</div>
              </div>
            </div>
            <div>
              <div className="mb-1.5 mt-3 text-[10px] tracking-wider text-slate-500 uppercase">Model features</div>
              <div className="flex flex-wrap gap-1">
                {(status?.features ?? []).map((f: string) => (
                  <span key={f} className="rounded bg-slate-800/80 px-1.5 py-0.5 text-[10px] text-slate-300">{f.replace(/_/g, " ")}</span>
                ))}
              </div>
            </div>
          </div>
        </Panel>
      </div>

      {/* per-state gains */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Panel className="col-span-1 overflow-hidden p-4 xl:col-span-2">
          <SectionTitle right={<span className="text-[10px] text-slate-500">latest evaluated round</span>}>
            Who benefits most — per-state MAE reduction
          </SectionTitle>
          {perState.length === 0 ? (
            <div className="py-16 text-center text-xs text-slate-500">Run a training session to populate per-state metrics.</div>
          ) : (
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={perState} margin={{ top: 6, right: 12, left: -14, bottom: 0 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="state_code" tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={{ stroke: "#334155" }} />
                <YAxis tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} unit="%" />
                <Tooltip contentStyle={{ background: "#0b1220", border: "1px solid #334155", borderRadius: 8, fontSize: 11 }} />
                <Bar dataKey="gain_pct" name="MAE gain vs local-only" fill="#34d399" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </Panel>

        <Panel className="overflow-hidden p-4">
          <SectionTitle>State model quality</SectionTitle>
          <div className="max-h-64 overflow-y-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="text-[9px] tracking-wider text-slate-500 uppercase">
                <tr className="border-b border-slate-800">
                  <th className="py-1.5 pr-2">State</th>
                  <th className="py-1.5 pr-2 text-right">Local MAE</th>
                  <th className="py-1.5 pr-2 text-right">Global</th>
                  <th className="py-1.5 text-right">Gain</th>
                </tr>
              </thead>
              <tbody>
                {(status?.per_state ?? []).slice(0, 40).map((s: any) => {
                  const gain = ((s.local_mae - s.global_mae) / s.local_mae) * 100;
                  return (
                    <tr key={s.state_code} className="border-b border-slate-800/50">
                      <td className="py-1.5 pr-2 text-slate-300">{s.state_name}</td>
                      <td className="num py-1.5 pr-2 text-right text-amber-300">{s.local_mae.toFixed(3)}</td>
                      <td className="num py-1.5 pr-2 text-right text-emerald-300">{s.global_mae.toFixed(3)}</td>
                      <td className={`num py-1.5 text-right ${gain > 0 ? "text-emerald-400" : "text-slate-600"}`}>
                        {gain > 0 ? `+${gain.toFixed(1)}%` : `${gain.toFixed(1)}%`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </div>
  );
}
