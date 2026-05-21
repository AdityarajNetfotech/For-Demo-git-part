import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Badge } from "@/components/ui/badge";
import { Server, Activity, Users, Database, Clock, AlertTriangle, Globe } from "lucide-react";

export default function SystemHealth() {
  const [data, setData] = useState(null);

  useEffect(() => {
    const fetch = () => api.get("/system/health").then((r) => setData(r.data));
    fetch();
    const t = setInterval(fetch, 5000);
    return () => clearInterval(t);
  }, []);

  if (!data) return <div className="text-slate-500">Loading…</div>;

  return (
    <div className="space-y-6 fade-up" data-testid="system-health-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">System Health</h1>
        <p className="text-sm text-slate-500 mt-1">Live infrastructure metrics · refreshes every 5s</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><Activity className="w-3.5 h-3.5" /> Uptime</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-emerald-700">{data.uptime_pct}%</div><div className="text-xs text-slate-500 mt-1">last 30 days</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><Clock className="w-3.5 h-3.5" /> Avg Response</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">{data.avg_response_ms}<span className="text-sm">ms</span></div><div className="text-xs text-slate-500 mt-1">p95: {data.p95_ms}ms</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><Users className="w-3.5 h-3.5" /> Sessions</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">{data.active_sessions}</div><div className="text-xs text-slate-500 mt-1">{data.api_rps} req/s</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><AlertTriangle className="w-3.5 h-3.5" /> Errors (1h)</div><div className={`font-outfit text-3xl font-semibold mt-1 tabular ${data.errors_last_hour > 0 ? "text-amber-700" : "text-emerald-700"}`}>{data.errors_last_hour}</div></Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="p-5"><div className="flex items-center gap-2 mb-3"><Database className="w-4 h-4 text-teal-600" /><h3 className="font-outfit text-lg font-medium">Database & Storage</h3></div>
          <div className="space-y-4 text-sm">
            <div><div className="flex justify-between mb-1"><span className="text-slate-700">DB Load</span><span className="text-slate-500 tabular">{data.db_load_pct}%</span></div><Progress value={data.db_load_pct} className="h-2" /></div>
            <div><div className="flex justify-between mb-1"><span className="text-slate-700">Storage</span><span className="text-slate-500 tabular">{data.storage_used_gb.toLocaleString()} / {data.storage_total_gb.toLocaleString()} GB</span></div><Progress value={(data.storage_used_gb/data.storage_total_gb)*100} className="h-2" /></div>
            <div className="flex items-center justify-between pt-2 border-t border-slate-200"><span className="text-xs text-slate-500">Active WebSocket clients</span><span className="font-outfit font-semibold tabular">{data.websockets_active}</span></div>
          </div>
        </Card>
        <Card className="p-5"><div className="flex items-center gap-2 mb-3"><Globe className="w-4 h-4 text-teal-600" /><h3 className="font-outfit text-lg font-medium">Region Status</h3></div>
          <div className="space-y-2">
            {data.regions.map((r) => (
              <div key={r.name} className="flex items-center justify-between p-3 bg-slate-50 rounded-lg" data-testid={`region-${r.name}`}>
                <div className="flex items-center gap-2"><span className="w-2 h-2 rounded-full bg-emerald-500 live-dot" /><span className="font-medium text-slate-900">{r.name}</span></div>
                <div className="text-xs text-slate-500 tabular">{r.latency_ms}ms · <Badge variant="outline" className="bg-emerald-50 text-emerald-800 border-emerald-200 ml-1">{r.status}</Badge></div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
