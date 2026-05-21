import { useEffect, useState, useCallback } from "react";
import {
  Activity, Database, Webhook, Globe, CheckCircle2, AlertTriangle, XCircle,
  Clock, RefreshCw, Server, Package, ExternalLink, Heart
} from "lucide-react";

// IMPORTANT: this page must work with NO auth. Use plain fetch, not the api
// client (which injects bearer tokens and could redirect to /login on 401).
const API_BASE = process.env.REACT_APP_BACKEND_URL;

const STATUS_TONE = {
  operational: { color: "text-emerald-700", bg: "bg-emerald-50", border: "border-emerald-200", dot: "bg-emerald-500", icon: CheckCircle2, label: "All systems operational" },
  degraded:    { color: "text-amber-700",   bg: "bg-amber-50",   border: "border-amber-200",   dot: "bg-amber-500",   icon: AlertTriangle, label: "Degraded performance" },
  outage:      { color: "text-rose-700",    bg: "bg-rose-50",    border: "border-rose-200",    dot: "bg-rose-500",    icon: XCircle,       label: "Major outage" },
};

const COMPONENT_META = {
  api:      { label: "REST API",       icon: Globe },
  mongodb:  { label: "Database",       icon: Database },
  webhooks: { label: "Webhook Delivery", icon: Webhook },
};

function fmtAgo(iso) {
  if (!iso) return "—";
  const sec = Math.floor((Date.now() - new Date(iso)) / 1000);
  if (sec < 60) return `${sec}s ago`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  return `${Math.floor(sec / 3600)}h ago`;
}

export default function StatusPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setRefreshing(true);
    try {
      const r = await fetch(`${API_BASE}/api/status`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      setData(await r.json());
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally { setRefreshing(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]);

  if (error && !data) {
    return (
      <div className="min-h-screen bg-slate-950 text-white grid place-items-center px-4">
        <div className="text-center max-w-md" data-testid="status-error">
          <XCircle className="w-12 h-12 text-rose-400 mx-auto mb-4" />
          <h1 className="font-outfit text-2xl font-semibold">Status unavailable</h1>
          <p className="text-slate-400 mt-2 text-sm">{error}</p>
          <button onClick={load} className="mt-4 px-4 py-2 bg-teal-600 hover:bg-teal-700 rounded text-sm" data-testid="retry-btn">Retry</button>
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="min-h-screen bg-slate-950 text-white grid place-items-center" data-testid="status-loading">
        <div className="flex items-center gap-2 text-slate-400">
          <Activity className="w-4 h-4 animate-pulse" /> Loading status…
        </div>
      </div>
    );
  }

  const tone = STATUS_TONE[data.status] || STATUS_TONE.operational;
  const ToneIcon = tone.icon;

  return (
    <div className="min-h-screen bg-slate-950 text-white" data-testid="status-page">
      {/* Header */}
      <header className="border-b border-slate-800/80">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 py-5 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-teal-500 grid place-items-center"><Heart className="w-4 h-4 text-white" /></div>
            <div>
              <div className="font-outfit text-base font-semibold">Meridian HMS</div>
              <div className="text-[11px] text-slate-400">Public system status</div>
            </div>
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-400">
            <span className="hidden sm:inline">v{data.version}</span>
            <button
              onClick={load}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-slate-700 hover:bg-slate-800/80 disabled:opacity-50"
              data-testid="status-refresh"
            >
              <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-4 sm:px-6 py-10 space-y-8">
        {/* Hero status */}
        <section className={`rounded-xl border ${tone.border} ${tone.bg} bg-opacity-5 p-6 sm:p-8 backdrop-blur`} data-testid="status-hero">
          <div className="flex items-center gap-3">
            <ToneIcon className={`w-7 h-7 ${tone.color}`} />
            <h1 className={`font-outfit text-2xl sm:text-3xl font-semibold ${tone.color}`}>
              {tone.label}
            </h1>
          </div>
          <div className="text-xs text-slate-400 mt-3 flex flex-wrap gap-x-4 gap-y-1">
            <span>Uptime: <span className="text-slate-200 tabular">{data.uptime_human}</span></span>
            <span>Last checked: <span className="text-slate-200">{fmtAgo(data.checked_at)}</span></span>
            <span>Auto-refresh: 30s</span>
          </div>
        </section>

        {/* Components */}
        <section data-testid="status-components">
          <h2 className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-3">Components</h2>
          <div className="space-y-2">
            {Object.entries(data.components).map(([key, c]) => {
              const meta = COMPONENT_META[key] || { label: key, icon: Server };
              const Icon = meta.icon;
              const t = STATUS_TONE[c.status] || STATUS_TONE.operational;
              return (
                <div key={key} className="flex items-center justify-between border border-slate-800 rounded-lg px-4 py-3 bg-slate-900/40" data-testid={`component-${key}`}>
                  <div className="flex items-center gap-3 min-w-0">
                    <Icon className="w-4 h-4 text-slate-400 flex-shrink-0" />
                    <div className="min-w-0">
                      <div className="font-medium text-slate-100">{meta.label}</div>
                      <div className="text-xs text-slate-500 mt-0.5 truncate">
                        {key === "mongodb" && c.latency_ms != null && <>Latency: <span className="text-slate-300 tabular">{c.latency_ms}ms</span> · v{c.version || "—"}</>}
                        {key === "webhooks" && c.success_rate_pct != null && <>Success rate: <span className="text-slate-300 tabular">{c.success_rate_pct}%</span> · last {c.sample_size}</>}
                        {key === "webhooks" && c.success_rate_pct == null && <>No recent deliveries</>}
                        {key === "api" && <>Responding</>}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0">
                    <span className={`w-2 h-2 rounded-full ${t.dot}`}></span>
                    <span className={`text-xs uppercase tracking-wide font-semibold ${t.color}`}>{c.status}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Metrics */}
        <section data-testid="status-metrics">
          <h2 className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-3">Metrics · trailing 24h</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="border border-slate-800 rounded-lg px-4 py-4 bg-slate-900/40">
              <div className="text-xs text-slate-500 flex items-center gap-1.5"><Activity className="w-3 h-3" /> Audit events</div>
              <div className="font-outfit text-3xl font-semibold tabular mt-1.5">{data.metrics?.audit_events_24h ?? "—"}</div>
            </div>
            <div className="border border-slate-800 rounded-lg px-4 py-4 bg-slate-900/40">
              <div className="text-xs text-slate-500 flex items-center gap-1.5"><Clock className="w-3 h-3" /> Backend uptime</div>
              <div className="font-outfit text-3xl font-semibold tabular mt-1.5">{data.uptime_human}</div>
            </div>
            <div className="border border-slate-800 rounded-lg px-4 py-4 bg-slate-900/40">
              <div className="text-xs text-slate-500 flex items-center gap-1.5"><Database className="w-3 h-3" /> DB latency</div>
              <div className="font-outfit text-3xl font-semibold tabular mt-1.5">
                {data.components.mongodb.latency_ms != null ? <>{data.components.mongodb.latency_ms}<span className="text-base text-slate-500 ml-0.5">ms</span></> : "—"}
              </div>
            </div>
          </div>
        </section>

        {/* SDKs */}
        <section data-testid="status-sdks">
          <h2 className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-3">Partner SDKs</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {Object.entries(data.sdks).map(([k, sdk]) => (
              <a
                key={k}
                href={sdk.registry}
                target="_blank" rel="noreferrer"
                className="group border border-slate-800 rounded-lg px-4 py-4 bg-slate-900/40 hover:bg-slate-900/80 hover:border-teal-700 transition flex items-center justify-between gap-3"
                data-testid={`sdk-${k}`}
              >
                <div className="flex items-center gap-3 min-w-0">
                  <Package className="w-4 h-4 text-teal-400 flex-shrink-0" />
                  <div className="min-w-0">
                    <code className="font-mono text-sm text-slate-100 break-all">{sdk.name}</code>
                    <div className="text-xs text-slate-500 mt-0.5">v{sdk.version} · {k === "python" ? "PyPI" : "npm"}</div>
                  </div>
                </div>
                <ExternalLink className="w-3.5 h-3.5 text-slate-500 group-hover:text-teal-400 flex-shrink-0" />
              </a>
            ))}
          </div>
        </section>

        {/* Footer */}
        <footer className="text-center text-xs text-slate-500 pt-8 pb-4 border-t border-slate-800/60">
          <a href="/login" className="text-slate-400 hover:text-teal-400" data-testid="status-login-link">Sign in →</a>
          <span className="mx-2">·</span>
          <a href="/webhooks/onboard" className="text-slate-400 hover:text-teal-400">Partner Onboarding</a>
          <div className="mt-2">© Meridian HMS · powered by FastAPI + React + MongoDB</div>
        </footer>
      </main>
    </div>
  );
}
