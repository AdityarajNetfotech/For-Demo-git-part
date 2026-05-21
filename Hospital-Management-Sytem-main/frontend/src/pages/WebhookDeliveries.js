import { useEffect, useState, useCallback } from "react";
import { useParams, Link } from "react-router-dom";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  ArrowLeft, Webhook, Clock, RefreshCw, CheckCircle2, XCircle,
  ChevronDown, ChevronRight, Loader2, Send, Activity
} from "lucide-react";
import { toast } from "sonner";

const STATUS_TONE = (ok, code) => {
  if (ok) return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (code && code >= 400 && code < 500) return "bg-amber-50 text-amber-800 border-amber-200";
  return "bg-rose-50 text-rose-700 border-rose-200";
};

function fmtTs(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function fmtAgo(iso) {
  if (!iso) return "";
  const sec = Math.floor((Date.now() - new Date(iso)) / 1000);
  if (sec < 60) return `${sec}s ago`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  return `${Math.floor(sec / 86400)}d ago`;
}

export default function WebhookDeliveries() {
  const { wid } = useParams();
  const [data, setData] = useState(null);
  const [expanded, setExpanded] = useState({});
  const [retrying, setRetrying] = useState({});
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setRefreshing(true);
    try {
      const r = await api.get(`/webhooks/${wid}/deliveries`);
      setData(r.data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to load deliveries");
    } finally { setRefreshing(false); }
  }, [wid]);

  useEffect(() => { load(); }, [load]);

  // Auto-refresh every 15s while page is open
  useEffect(() => {
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);

  const retry = async (deliveryId) => {
    setRetrying((s) => ({ ...s, [deliveryId]: true }));
    try {
      const { data: r } = await api.post(`/webhooks/${wid}/retry`, { delivery_id: deliveryId });
      if (r.ok) toast.success(`Retry succeeded · HTTP ${r.status_code} (${r.elapsed_ms}ms)`);
      else toast.error(`Retry failed · ${r.error || `HTTP ${r.status_code}`}`);
      await load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Retry failed");
    } finally {
      setRetrying((s) => ({ ...s, [deliveryId]: false }));
    }
  };

  if (!data) {
    return (
      <div className="text-slate-500 flex items-center gap-2 fade-up" data-testid="deliveries-loading">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading delivery history…
      </div>
    );
  }

  const { webhook: wh, deliveries } = data;
  const total = deliveries.length;
  const ok_count = deliveries.filter((d) => d.ok).length;
  const fail_count = total - ok_count;
  const avg_latency = total
    ? Math.round(deliveries.reduce((sum, d) => sum + (d.elapsed_ms || 0), 0) / total)
    : 0;
  const successPct = total ? Math.round((ok_count / total) * 100) : 0;

  return (
    <div className="space-y-6 fade-up max-w-5xl mx-auto" data-testid="deliveries-page">
      <div className="flex items-end justify-between gap-3 flex-wrap">
        <div>
          <Link to="/webhooks" className="text-sm text-teal-700 hover:underline inline-flex items-center gap-1.5 mb-2" data-testid="back-link">
            <ArrowLeft className="w-3.5 h-3.5" /> Back to webhooks
          </Link>
          <div className="flex items-center gap-2">
            <Webhook className="w-5 h-5 text-teal-600" />
            <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{wh.name}</h1>
            <Badge variant="outline" className={wh.active ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-slate-100 text-slate-600 border-slate-200"}>
              {wh.active ? "Active" : "Paused"}
            </Badge>
          </div>
          <div className="text-xs font-mono text-slate-500 mt-1.5 break-all">{wh.id} · {wh.url}</div>
          <div className="flex flex-wrap gap-1.5 mt-2">
            {wh.events.map((e) => <Badge key={e} variant="outline" className="bg-sky-50 text-sky-700 border-sky-200 font-mono text-[10px]">{e}</Badge>)}
          </div>
        </div>
        <Button onClick={load} disabled={refreshing} variant="outline" className="h-9" data-testid="refresh-btn">
          {refreshing ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <RefreshCw className="w-4 h-4 mr-2" />}
          Refresh
        </Button>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Card className="p-4">
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Last 50 attempts</div>
          <div className="font-outfit text-3xl font-semibold mt-1 tabular">{total}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1"><CheckCircle2 className="w-3 h-3 text-emerald-600" /> Success</div>
          <div className="font-outfit text-3xl font-semibold mt-1 tabular text-emerald-700">{successPct}%</div>
          <div className="text-xs text-slate-500 mt-0.5 tabular">{ok_count} of {total}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1"><XCircle className="w-3 h-3 text-rose-600" /> Failed</div>
          <div className="font-outfit text-3xl font-semibold mt-1 tabular text-rose-700">{fail_count}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1"><Activity className="w-3 h-3 text-slate-500" /> Avg latency</div>
          <div className="font-outfit text-3xl font-semibold mt-1 tabular">{avg_latency}<span className="text-base text-slate-500 ml-0.5">ms</span></div>
        </Card>
      </div>

      {/* Delivery log */}
      <Card className="bg-white">
        <div className="p-4 border-b border-slate-200 flex items-center justify-between">
          <h3 className="font-outfit text-lg font-medium text-slate-900">Delivery Log</h3>
          <span className="text-xs text-slate-500">Auto-refresh · 15s</span>
        </div>

        {deliveries.length === 0 ? (
          <div className="p-12 text-center text-sm text-slate-500" data-testid="empty-deliveries">
            <Send className="w-8 h-8 text-slate-300 mx-auto mb-3" />
            No delivery attempts yet. Trigger an event or use the Partner Onboarding wizard's test step.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {deliveries.map((d) => {
              const isOpen = expanded[d.id];
              return (
                <div key={d.id} className="px-4 py-3 hover:bg-slate-50/50 transition" data-testid={`delivery-${d.id}`}>
                  <button
                    onClick={() => setExpanded((s) => ({ ...s, [d.id]: !s[d.id] }))}
                    className="w-full flex items-center gap-3 text-left"
                    data-testid={`expand-${d.id}`}
                  >
                    {isOpen ? <ChevronDown className="w-4 h-4 text-slate-400 flex-shrink-0" /> : <ChevronRight className="w-4 h-4 text-slate-400 flex-shrink-0" />}
                    <Badge variant="outline" className={`${STATUS_TONE(d.ok, d.status_code)} font-mono text-[10px]`}>
                      {d.ok ? "✓" : "✗"} HTTP {d.status_code || "ERR"}
                    </Badge>
                    <code className="text-xs font-mono text-slate-700 flex-shrink-0">{d.event}</code>
                    <span className="text-xs text-slate-500 tabular flex items-center gap-1 ml-auto">
                      <Clock className="w-3 h-3" />{fmtAgo(d.ts)}
                    </span>
                    <span className="text-xs text-slate-500 tabular w-16 text-right">{d.elapsed_ms}ms</span>
                  </button>

                  {isOpen && (
                    <div className="mt-3 ml-7 space-y-3 text-sm">
                      <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-xs">
                        <div><span className="text-slate-500 block">Delivery ID</span><code className="font-mono text-slate-800">{d.id}</code></div>
                        <div><span className="text-slate-500 block">Timestamp</span><span className="tabular">{fmtTs(d.ts)}</span></div>
                        <div><span className="text-slate-500 block">Latency</span><span className="tabular">{d.elapsed_ms}ms</span></div>
                      </div>

                      {d.error && (
                        <div className="bg-rose-50 border border-rose-200 rounded p-3" data-testid={`error-${d.id}`}>
                          <div className="text-xs uppercase tracking-widest text-rose-700 font-semibold mb-1">Error</div>
                          <code className="text-xs text-rose-900 font-mono break-all">{d.error}</code>
                        </div>
                      )}

                      <div>
                        <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-1">Request body (preview · 512B)</div>
                        <pre className="bg-slate-900 text-slate-100 text-xs p-3 rounded overflow-x-auto font-mono" data-testid={`body-${d.id}`}>{d.request_body_preview}</pre>
                      </div>

                      {!d.ok && (
                        <div className="flex justify-end">
                          <Button
                            size="sm"
                            onClick={() => retry(d.id)}
                            disabled={retrying[d.id]}
                            className="bg-teal-700 hover:bg-teal-800 text-white"
                            data-testid={`retry-${d.id}`}
                          >
                            {retrying[d.id] ? <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5 mr-1.5" />}
                            Retry probe
                          </Button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <div className="text-xs text-slate-500">
        Note: For storage hygiene we persist only a 512-byte preview of each delivery body and never the full PHI payload.
        Retry sends a synthetic event of the same type so partners can verify reachability without re-leaking patient data.
      </div>
    </div>
  );
}
