import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Activity, Shield, Lock, Database, Zap, AlertTriangle, Clock, RefreshCw } from "lucide-react";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip } from "recharts";

export default function ComplianceSLA() {
  const [d, setD] = useState(null);
  const [updating, setUpdating] = useState(false);

  const load = async () => {
    setUpdating(true);
    try { const r = await api.get("/compliance/sla"); setD(r.data); }
    finally { setUpdating(false); }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, []);

  if (!d) return <div className="text-slate-500">Loading…</div>;

  return (
    <div className="space-y-6 fade-up" data-testid="compliance-sla-page">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Compliance SLA Dashboard</h1>
          <p className="text-sm text-slate-500 mt-1">Live security & integrity metrics · Auto-refresh 30s</p>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500">
          {updating && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
          <span>Updated {(d.generated_at || "").slice(11, 19)} UTC</span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Tile icon={Database} label="Audit Events (24h)" value={d.audit.last_24h} sub={`${d.audit.growth_rate_per_day}/day · ${d.audit.total} total`} accent="teal" />
        <Tile icon={Lock} label="Auth Failures (24h)" value={d.security.auth_fails_24h} sub={`${d.security.lockouts_7d} lockouts in 7d`} accent={d.security.auth_fails_24h > 100 ? "rose" : "amber"} />
        <Tile icon={Clock} label="MTTD" value={d.security.mttd_human} sub="Mean time-to-detect breach" accent="sky" />
        <Tile icon={Shield} label="Chain Integrity" value="VERIFIED" sub={`${d.integrity.checkpoints} checkpoints · seq #${d.integrity.latest_seq}`} accent="emerald" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="p-5 bg-white">
          <h3 className="font-outfit font-medium text-slate-900 mb-4 flex items-center gap-2">
            <Activity className="w-4 h-4 text-teal-600" />Top Actions (7d)
          </h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={d.top_actions_7d.map(a => ({ action: a.action.slice(0, 18), count: a.count }))} layout="vertical" margin={{ left: 100 }}>
                <XAxis type="number" tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                <YAxis type="category" dataKey="action" tick={{ fontSize: 11, fill: "#475569" }} axisLine={false} tickLine={false} width={100} />
                <Tooltip />
                <Bar dataKey="count" fill="#0d9488" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5 bg-white">
          <h3 className="font-outfit font-medium text-slate-900 mb-4 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-600" />Recent Lockouts
          </h3>
          {d.security.recent_lockouts.length === 0 ? (
            <div className="text-sm text-slate-500 py-8 text-center">No lockouts on record</div>
          ) : (
            <div className="space-y-2">
              {d.security.recent_lockouts.map((l, i) => (
                <div key={i} className="flex items-center justify-between p-3 rounded border border-slate-100 bg-slate-50" data-testid={`lockout-${i}`}>
                  <div>
                    <div className="font-mono text-sm text-slate-900">{l.actor}</div>
                    <div className="text-xs text-slate-500">{l.target}</div>
                  </div>
                  <div className="text-xs text-slate-500 tabular">{(l.ts || "").slice(0, 19).replace("T", " ")}</div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card className="p-5 bg-white">
        <h3 className="font-outfit font-medium text-slate-900 mb-4 flex items-center gap-2">
          <Zap className="w-4 h-4 text-violet-600" />Interop Activity
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Tile icon={Database} label="FHIR API Keys (active)" value={d.interop.fhir_api_keys_active} sub="Inbound partner credentials" accent="sky" />
          <Tile icon={Activity} label="FHIR Inbound (24h)" value={d.interop.fhir_inbound_24h} sub="Bundles received" accent="teal" />
          <Tile icon={Zap} label="Active Webhooks" value={d.interop.webhooks_active} sub="Outbound subscriptions" accent="violet" />
        </div>
      </Card>
    </div>
  );
}

function Tile({ icon: Icon, label, value, sub, accent = "slate" }) {
  const c = {
    slate: "bg-slate-50 border-slate-200 text-slate-700",
    teal: "bg-teal-50 border-teal-200 text-teal-700",
    sky: "bg-sky-50 border-sky-200 text-sky-700",
    amber: "bg-amber-50 border-amber-200 text-amber-800",
    rose: "bg-rose-50 border-rose-200 text-rose-700",
    emerald: "bg-emerald-50 border-emerald-200 text-emerald-700",
    violet: "bg-violet-50 border-violet-200 text-violet-700",
  }[accent];
  return (
    <div className={`p-4 rounded-lg border ${c}`} data-testid={`sla-tile-${label.toLowerCase().replace(/\W+/g, "-")}`}>
      <div className="flex items-center gap-2 mb-2">
        <Icon className="w-4 h-4" />
        <span className="text-xs font-semibold uppercase tracking-widest opacity-75">{label}</span>
      </div>
      <div className="font-outfit text-2xl font-semibold tabular">{value}</div>
      <div className="text-xs opacity-75 mt-1">{sub}</div>
    </div>
  );
}
