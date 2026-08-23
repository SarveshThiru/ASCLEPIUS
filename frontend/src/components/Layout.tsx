import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity, AlertTriangle, ArrowLeftRight, Building2, Menu, Network,
  FlaskConical, Play, WifiOff, X, Zap,
} from "lucide-react";
import { post, useConnection, useLive } from "../lib/api";
import { simTimeLabel } from "../lib/fmt";

const NAV = [
  { to: "/", label: "Overview", icon: Activity, end: true },
  { to: "/facilities", label: "Facilities", icon: Building2 },
  { to: "/alerts", label: "Early Warnings", icon: AlertTriangle },
  { to: "/redistribution", label: "Redistribution", icon: ArrowLeftRight },
  { to: "/federation", label: "Federation", icon: Network },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const overview = useLive<any>("/overview", 5000);
  return (
    <nav className="mt-2 flex-1 space-y-1 px-3">
      {NAV.map((n) => (
        <NavLink
          key={n.to}
          to={n.to}
          end={n.end}
          onClick={onNavigate}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors ${
              isActive
                ? "bg-cyan-500/10 font-semibold text-cyan-300 ring-1 ring-cyan-500/30"
                : "text-slate-400 hover:bg-slate-800/50 hover:text-slate-200"
            }`
          }
        >
          <n.icon size={17} />
          {n.label}
          {n.to === "/alerts" && overview?.open_alerts && (
            <span className="num ml-auto rounded bg-rose-500/20 px-1.5 text-[11px] font-bold text-rose-300">
              {(overview.open_alerts.CRITICAL ?? 0) + (overview.open_alerts.HIGH ?? 0)}
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

export default function Layout() {
  const overview = useLive<any>("/overview", 5000);
  const online = useConnection();
  const navigate = useNavigate();
  const [navOpen, setNavOpen] = useState(false);
  const [ticking, setTicking] = useState(false);
  const [spawning, setSpawning] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const flash = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 4000);
  };

  const advanceTick = async () => {
    setTicking(true);
    try {
      await post("/sim/tick", {});
    } catch {
      flash("Tick failed — health grid unreachable.");
    } finally {
      setTicking(false);
    }
  };

  const triggerOutbreak = async () => {
    setSpawning(true);
    try {
      await post("/sim/outbreak", {});
      navigate("/alerts");
    } catch {
      flash("Could not seed outbreak — health grid unreachable.");
    } finally {
      setSpawning(false);
    }
  };

  return (
    <div className="flex h-full min-h-screen">
      {/* mobile backdrop */}
      {navOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-950/70 backdrop-blur-sm lg:hidden"
          onClick={() => setNavOpen(false)}
        />
      )}

      {/* sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-64 shrink-0 flex-col border-r border-slate-800/70 bg-slate-950 transition-transform duration-200 lg:static lg:w-56 lg:translate-x-0 lg:bg-slate-950/60 lg:transition-none ${
          navOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center gap-2.5 px-5 py-5">
          <div className="rounded-lg bg-gradient-to-br from-cyan-500 to-emerald-500 p-1.5 text-slate-950">
            <FlaskConical size={20} strokeWidth={2.4} />
          </div>
          <div>
            <div className="text-[15px] leading-tight font-bold tracking-tight text-slate-100">ASCLEPIUS</div>
            <div className="text-[10px] tracking-widest text-slate-500 uppercase">National Health Grid</div>
          </div>
          <button
            onClick={() => setNavOpen(false)}
            className="ml-auto rounded-lg border border-slate-700 p-1.5 text-slate-400 lg:hidden"
            aria-label="Close navigation"
          >
            <X size={16} />
          </button>
        </div>
        <NavLinks onNavigate={() => setNavOpen(false)} />
        <div className="hidden border-t border-slate-800/70 p-4 text-[11px] leading-relaxed text-slate-500 md:block">
          Federated AI for India's PHC network — forecasting, early warning & cross-district redistribution.
          <div className="mt-2 text-slate-600">Synthetic demonstration data</div>
        </div>
      </aside>

      {/* main */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center gap-3 border-b border-slate-800/70 bg-slate-950/40 px-4 backdrop-blur sm:px-6">
          <button
            onClick={() => setNavOpen(true)}
            className="rounded-lg border border-slate-700 p-2 text-slate-300 lg:hidden"
            aria-label="Open navigation"
          >
            <Menu size={16} />
          </button>
          <div className="flex items-center gap-2">
            <span className={`inline-block h-2 w-2 rounded-full ${online ? "live-dot bg-emerald-400" : "bg-rose-500"}`} />
            <span className={`text-xs font-bold tracking-widest ${online ? "text-emerald-300" : "text-rose-400"}`}>
              {online ? "LIVE" : "OFFLINE"}
            </span>
          </div>
          <div className="num hidden text-xs text-slate-400 sm:block">
            Sim clock · <span className="text-slate-200">{simTimeLabel(overview?.sim_time)}</span>
          </div>
          <div className="num hidden text-xs text-slate-500 xl:block">
            Tick #{overview?.tick ?? "—"} · {overview?.facilities_reporting ?? "—"} facilities reporting
          </div>
          <div className="ml-auto flex items-center gap-2">
            <button
              onClick={advanceTick}
              disabled={ticking || spawning}
              title="Advance tick"
              className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-500 hover:text-white disabled:opacity-50"
            >
              <Play size={13} /> <span className="hidden sm:inline">{ticking ? "Ticking…" : "Advance tick"}</span>
            </button>
            <button
              onClick={triggerOutbreak}
              disabled={ticking || spawning}
              title="Trigger outbreak"
              className="flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-semibold text-rose-300 hover:bg-rose-500/20 disabled:opacity-50"
            >
              <Zap size={13} /> <span className="hidden sm:inline">{spawning ? "Seeding…" : "Trigger outbreak"}</span>
            </button>
          </div>
        </header>

        {!online && (
          <div className="flex items-center justify-center gap-2 border-b border-rose-500/30 bg-rose-500/10 px-4 py-1.5 text-[11px] font-semibold text-rose-300">
            <WifiOff size={12} /> Lost contact with the health grid — retrying automatically…
          </div>
        )}

        <main className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-6">
          <Outlet context={overview} />
        </main>
      </div>

      {toast && (
        <div className="fixed bottom-5 left-1/2 z-[60] -translate-x-1/2 rounded-xl border border-slate-600 bg-slate-900 px-4 py-2.5 text-xs font-semibold text-slate-200 shadow-2xl">
          {toast}
        </div>
      )}
    </div>
  );
}
