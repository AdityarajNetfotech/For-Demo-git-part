import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { FlaskConical, Search, AlertTriangle, CheckCircle2, Clock, Paperclip } from "lucide-react";

const URGENCY_STYLES = {
  high:   "bg-rose-50 text-rose-700 border-rose-200",
  medium: "bg-amber-50 text-amber-800 border-amber-200",
  low:    "bg-slate-50 text-slate-600 border-slate-200",
};
const STATUS_ICONS = {
  Pending:           { icon: Clock,         color: "text-slate-500" },
  "In Progress":     { icon: Clock,         color: "text-sky-600" },
  "Awaiting Review": { icon: Clock,         color: "text-amber-600" },
  Verified:          { icon: CheckCircle2,  color: "text-emerald-600" },
  Dispatched:        { icon: CheckCircle2,  color: "text-emerald-700" },
};

export default function LabTracking() {
  const [orders, setOrders] = useState([]);
  const [q, setQ] = useState("");
  const [urgencyFilter, setUrgencyFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  const load = () => api.get("/lab/my-orders").then((r) => setOrders(r.data));
  useEffect(() => {
    load();
    const t = setInterval(load, 20000);
    const onChange = () => load();
    window.addEventListener("hms:hospital-changed", onChange);
    return () => { clearInterval(t); window.removeEventListener("hms:hospital-changed", onChange); };
  }, []);

  const filtered = orders.filter((o) => {
    const text = `${o.order_id} ${o.test} ${o.patient_uhid} ${o.patient_name} ${o.ai_triage}`.toLowerCase();
    if (q && !text.includes(q.toLowerCase())) return false;
    if (urgencyFilter !== "all" && o.urgency !== urgencyFilter) return false;
    if (statusFilter !== "all" && o.status !== statusFilter) return false;
    return true;
  });

  const counts = {
    total: orders.length,
    high: orders.filter((o) => o.urgency === "high").length,
    pending: orders.filter((o) => o.status === "Pending" || o.status === "In Progress").length,
    awaiting: orders.filter((o) => o.status === "Awaiting Review").length,
    done: orders.filter((o) => o.status === "Verified" || o.status === "Dispatched").length,
  };

  return (
    <div className="space-y-6 fade-up" data-testid="lab-tracking-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Lab Order Tracking</h1>
        <p className="text-sm text-slate-500 mt-1">Status of all tests you've ordered · AI-flagged urgent results highlighted</p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <Stat label="Total Orders" value={counts.total} />
        <Stat label="High Urgency" value={counts.high} accent="rose" />
        <Stat label="In Progress"  value={counts.pending} accent="sky" />
        <Stat label="Awaiting Review" value={counts.awaiting} accent="amber" />
        <Stat label="Done" value={counts.done} accent="emerald" />
      </div>

      <Card className="p-4 bg-white">
        <div className="flex flex-wrap gap-3 mb-4">
          <div className="relative flex-1 min-w-[240px]">
            <Search className="w-4 h-4 absolute left-3 top-2.5 text-slate-400" />
            <Input className="pl-9" placeholder="Search by UHID, order, test, patient…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="lab-tracking-search" />
          </div>
          <Select value={urgencyFilter} onValueChange={setUrgencyFilter}>
            <SelectTrigger className="w-36" data-testid="urgency-filter"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All urgency</SelectItem>
              <SelectItem value="high">High</SelectItem>
              <SelectItem value="medium">Medium</SelectItem>
              <SelectItem value="low">Low</SelectItem>
            </SelectContent>
          </Select>
          <Select value={statusFilter} onValueChange={setStatusFilter}>
            <SelectTrigger className="w-44" data-testid="status-filter"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All status</SelectItem>
              <SelectItem value="Pending">Pending</SelectItem>
              <SelectItem value="In Progress">In Progress</SelectItem>
              <SelectItem value="Awaiting Review">Awaiting Review</SelectItem>
              <SelectItem value="Verified">Verified</SelectItem>
              <SelectItem value="Dispatched">Dispatched</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                <th className="text-left py-2.5 px-3 font-semibold">Order</th>
                <th className="text-left py-2.5 px-3 font-semibold">Patient</th>
                <th className="text-left py-2.5 px-3 font-semibold">Test</th>
                <th className="text-left py-2.5 px-3 font-semibold">AI Triage</th>
                <th className="text-left py-2.5 px-3 font-semibold">Urgency</th>
                <th className="text-left py-2.5 px-3 font-semibold">Status</th>
                <th className="text-left py-2.5 px-3 font-semibold">Ordered</th>
                <th className="text-center py-2.5 px-3 font-semibold">Files</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((o) => {
                const SI = STATUS_ICONS[o.status] || STATUS_ICONS.Pending;
                const isFlagged = o.urgency === "high" && o.ai_triage && o.ai_triage !== "Normal" && o.ai_triage !== "Pending";
                return (
                  <tr key={o.order_id} className={`hover:bg-slate-50 ${isFlagged ? "bg-rose-50/40" : ""}`} data-testid={`lab-row-${o.order_id}`}>
                    <td className="py-3 px-3 font-mono text-xs">{o.order_id}</td>
                    <td className="py-3 px-3">
                      <div className="font-medium text-slate-900">{o.patient_name}</div>
                      <div className="font-mono text-xs text-slate-500">{o.patient_uhid}</div>
                    </td>
                    <td className="py-3 px-3 font-medium text-slate-900">{o.test}</td>
                    <td className="py-3 px-3">
                      {isFlagged ? (
                        <span className="inline-flex items-center gap-1.5 text-rose-700 font-medium">
                          <AlertTriangle className="w-3.5 h-3.5" />{o.ai_triage}
                        </span>
                      ) : (
                        <span className="text-slate-600">{o.ai_triage || "—"}</span>
                      )}
                    </td>
                    <td className="py-3 px-3">
                      <Badge variant="outline" className={URGENCY_STYLES[o.urgency] || URGENCY_STYLES.low}>
                        {(o.urgency || "low").toUpperCase()}
                      </Badge>
                    </td>
                    <td className="py-3 px-3">
                      <span className={`inline-flex items-center gap-1.5 ${SI.color}`}>
                        <SI.icon className="w-3.5 h-3.5" />{o.status}
                      </span>
                    </td>
                    <td className="py-3 px-3 text-xs text-slate-500">{(o.ordered_at || "").slice(0, 16).replace("T", " ")}</td>
                    <td className="py-3 px-3 text-center">
                      {o.attachment_count > 0 ? (
                        <span className="inline-flex items-center gap-1 text-slate-700">
                          <Paperclip className="w-3.5 h-3.5" />{o.attachment_count}
                        </span>
                      ) : <span className="text-slate-300">—</span>}
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={8} className="text-center py-10 text-slate-500">
                    <FlaskConical className="w-8 h-8 mx-auto text-slate-300 mb-2" />
                    No matching orders
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Stat({ label, value, accent = "slate" }) {
  const c = {
    slate:   "bg-slate-50 border-slate-200 text-slate-700",
    rose:    "bg-rose-50 border-rose-200 text-rose-700",
    sky:     "bg-sky-50 border-sky-200 text-sky-700",
    amber:   "bg-amber-50 border-amber-200 text-amber-700",
    emerald: "bg-emerald-50 border-emerald-200 text-emerald-700",
  }[accent];
  return (
    <div className={`p-4 rounded-lg border ${c}`} data-testid={`stat-${label.toLowerCase().replace(/ /g, "-")}`}>
      <div className="text-xs uppercase tracking-widest font-semibold opacity-75">{label}</div>
      <div className="font-outfit text-2xl font-semibold mt-1 tabular">{value}</div>
    </div>
  );
}
