import { useMemo, useState } from "react";
import { ArrowRight, ArrowLeftRight, CheckCheck, Download, Globe2, Route, Timer } from "lucide-react";
import { getJson, post, useLive } from "../lib/api";
import { fmt } from "../lib/fmt";
import { Panel, SectionTitle } from "../components/ui";

export default function Redistribution() {
  const drugs = useLive<any>("/drugs", 60000);
  const [drug, setDrug] = useState("");
  const [plan, setPlan] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastExecuted, setLastExecuted] = useState<number | null>(null);
  const overview = useLive<any>("/overview", 5000);

  const generate = async () => {
    setBusy(true);
    setError(null);
    try {
      const p = await getJson(`/redistribution${drug ? `?drug=${drug}` : ""}`);
      setPlan(p);
      setLastExecuted(null);
    } catch (e: any) {
      setError(`Planner failed (${e?.message ?? "network error"}). Is the API up?`);
    } finally {
      setBusy(false);
    }
  };

  const executeAll = async () => {
    if (!plan?.moves?.length) return;
    setBusy(true);
    setError(null);
    try {
      const r = await post("/redistribution/execute", { ids: plan.moves.map((m: any) => m.id) });
      setLastExecuted(r.n);
      await generate();
    } catch (e: any) {
      setError(`Dispatch failed (${e?.message ?? "network error"}).`);
    } finally {
      setBusy(false);
    }
  };

  const executeOne = async (id: number) => {
    setBusy(true);
    setError(null);
    try {
      const r = await post("/redistribution/execute", { ids: [id] });
      setLastExecuted((n) => (n ?? 0) + r.n);
      setPlan((p: any) => ({ ...p, moves: p.moves.filter((m: any) => m.id !== id), n_moves: p.n_moves - 1 }));
    } catch (e: any) {
      setError(`Dispatch failed (${e?.message ?? "network error"}).`);
    } finally {
      setBusy(false);
    }
  };

  const exportCsv = () => {
    if (!plan?.moves?.length) return;
    const headers = [
      "move_id", "drug", "qty", "from_facility", "from_state",
      "to_facility", "to_state", "distance_km", "eta_hours",
      "crosses_state", "receiver_cover_before_days", "receiver_cover_after_days",
    ];
    const lines = plan.moves.map((m: any) =>
      [
        m.id, m.drug_code, m.qty, m.from_facility, m.from_state,
        m.to_facility, m.to_state, m.distance_km, m.eta_hours,
        m.crosses_state ? "yes" : "no", m.receiver_cover_before, m.receiver_cover_after,
      ]
        .map((v) => `"${String(v).replaceAll('"', '""')}"`)
        .join(","),
    );
    const blob = new Blob([[headers.join(","), ...lines].join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `asclepius-transfer-plan-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "")}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const summary = useMemo(() => plan, [plan]);

  return (
    <div className="space-y-4">
      {/* controls */}
      <Panel className="flex flex-wrap items-center gap-3 p-4">
        <ArrowLeftRight size={18} className="text-cyan-300" />
        <div className="min-w-0">
          <div className="text-sm font-semibold text-slate-100">Automated cross-district redistribution</div>
          <div className="text-[11px] text-slate-500">
            Donors keep a 21-day safety reserve · receivers topped toward 21 days · inter-state legs need nodal sign-off
          </div>
        </div>
        <select
          value={drug}
          onChange={(e) => { setDrug(e.target.value); setPlan(null); }}
          className="ml-auto rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
        >
          <option value="">All essential drugs</option>
          {(drugs?.drugs ?? []).map((d: any) => (
            <option key={d.code} value={d.code}>{d.name}</option>
          ))}
        </select>
        <button
          onClick={generate}
          disabled={busy}
          className="rounded-lg bg-cyan-500/90 px-3.5 py-1.5 text-xs font-bold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
        >
          {busy ? "Optimising…" : "Generate transfer plan"}
        </button>
      </Panel>

      {error && (
        <div className="flex items-center justify-between rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs font-semibold text-rose-200">
          {error}
          <button onClick={() => setError(null)} className="text-rose-300 hover:text-white">dismiss</button>
        </div>
      )}

      {/* executed banner */}
      {lastExecuted !== null && lastExecuted > 0 && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs font-semibold text-emerald-200">
          ✓ Dispatched {lastExecuted} transfer{lastExecuted > 1 ? "s" : ""}. Stock ledgers updated; early warnings re-evaluated.
        </div>
      )}

      {!summary ? (
        <Panel className="flex flex-col items-center gap-3 py-20 text-center">
          <Route size={22} className="text-slate-600" />
          <div className="max-w-md text-sm text-slate-400">
            Generate a plan to let the optimizer pair surplus facilities with critical-shortage neighbours — nearest-first,
            reserve-aware, across district and state lines.
          </div>
          <div className="num text-[11px] text-slate-600">
            Network now: {fmt(overview?.facilities_at_risk)} facilities below safety buffer · {fmt(overview?.transfers_executed)} transfers executed to date
          </div>
        </Panel>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <StatChip label="Moves planned" value={fmt(summary.n_moves)} />
            <StatChip label="Units in motion" value={fmt(summary.total_units)} />
            <StatChip label="Avg distance" value={`${fmt(summary.avg_distance_km, 1)} km`} icon={<Route size={13} />} />
            <StatChip label="Cross-state legs" value={fmt(summary.cross_state_moves)} icon={<Globe2 size={13} />} />
            <StatChip label="Generated" value={new Date(summary.generated_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })} icon={<Timer size={13} />} />
          </div>

          <Panel className="overflow-hidden p-4">
            <SectionTitle
              right={
                <div className="flex items-center gap-2">
                  <button
                    onClick={exportCsv}
                    disabled={!summary.moves.length}
                    className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-[11px] font-bold text-slate-300 hover:border-cyan-500/50 hover:text-cyan-300 disabled:opacity-40"
                  >
                    <Download size={13} /> Export CSV
                  </button>
                  <button
                    onClick={executeAll}
                    disabled={busy || !summary.moves.length}
                    className="flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-[11px] font-bold text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-40"
                  >
                    <CheckCheck size={13} /> Execute all ({fmt(summary.n_moves)})
                  </button>
                </div>
              }
            >
              Recommended transfers (most urgent first)
            </SectionTitle>
            <div className="max-h-[52vh] overflow-auto">
              <table className="w-full min-w-[680px] text-left text-xs">
                <thead className="sticky top-0 bg-slate-950/90 text-[10px] tracking-wider text-slate-500 uppercase backdrop-blur">
                  <tr className="border-b border-slate-800">
                    <th className="py-2 pr-3">Drug</th>
                    <th className="py-2 pr-3">Donor → Receiver</th>
                    <th className="py-2 pr-3 text-right">Qty</th>
                    <th className="py-2 pr-3 text-right">Distance</th>
                    <th className="py-2 pr-3 text-right">ETA</th>
                    <th className="py-2 pr-3">Cover after</th>
                    <th className="py-2"></th>
                  </tr>
                </thead>
                <tbody>
                  {summary.moves.map((m: any) => (
                    <tr key={m.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                      <td className="py-2 pr-3 font-semibold text-slate-200">{m.drug_code}</td>
                      <td className="py-2 pr-3">
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-emerald-300">{m.from_name}</span>
                          <ArrowRight size={11} className="text-slate-600" />
                          <span className={`rounded px-1.5 py-0.5 ${m.receiver_cover_before < 3 ? "bg-rose-500/10 text-rose-300" : "bg-amber-500/10 text-amber-300"}`}>{m.to_name}</span>
                          {m.crosses_state && <span className="rounded border border-violet-500/40 bg-violet-500/10 px-1.5 py-0.5 text-[9px] font-bold tracking-wider text-violet-300 uppercase">Inter-state</span>}
                        </div>
                        <div className="mt-0.5 text-[10px] text-slate-600">{m.from_state} → {m.to_state}</div>
                      </td>
                      <td className="num py-2 pr-3 text-right font-semibold text-cyan-200">{fmt(m.qty)}</td>
                      <td className="num py-2 pr-3 text-right text-slate-400">{fmt(m.distance_km, 1)} km</td>
                      <td className="num py-2 pr-3 text-right text-slate-400">{fmt(m.eta_hours, 1)} h</td>
                      <td className="num py-2 pr-3 text-right">
                        <span className="text-rose-400">{Number(m.receiver_cover_before).toFixed(1)}d</span>
                        <ArrowRight size={10} className="mx-1 inline text-slate-600" />
                        <span className="text-emerald-300">{Number(m.receiver_cover_after).toFixed(1)}d</span>
                      </td>
                      <td className="py-2 text-right">
                        <button
                          onClick={() => executeOne(m.id)}
                          disabled={busy}
                          className="rounded border border-slate-700 px-2 py-1 text-[10px] font-semibold text-slate-300 hover:border-cyan-500/50 hover:text-cyan-300 disabled:opacity-40"
                        >
                          Execute
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}

function StatChip({ label, value, icon }: { label: string; value: string; icon?: any }) {
  return (
    <Panel className="panel-hover px-4 py-3">
      <div className="flex items-center gap-1.5 text-[10px] font-medium tracking-wide text-slate-500 uppercase">{icon}{label}</div>
      <div className="num mt-0.5 text-lg font-semibold text-slate-100">{value}</div>
    </Panel>
  );
}
