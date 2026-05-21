import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { FlaskConical, CheckCircle2, Send, Loader2 } from "lucide-react";
import { toast } from "sonner";

export default function LabResultEntry() {
  const [rows, setRows] = useState([]);
  const [active, setActive] = useState(null);
  const [findings, setFindings] = useState("");
  const [impression, setImpression] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => api.get("/lab/results").then((r) => setRows(r.data.results));
  useEffect(() => { load(); }, []);

  const select = (r) => {
    setActive(r);
    setFindings(r.findings || "");
    setImpression(r.impression || "");
  };

  const save = async (verified) => {
    if (!active) return;
    setBusy(true);
    try {
      await api.put(`/lab/results/${active.order_id}/enter`, { findings, impression, verified });
      toast.success(verified ? "Verified" : "Saved as draft");
      load(); if (verified) setActive(null);
    } catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
    finally { setBusy(false); }
  };

  const dispatch = async () => {
    if (!active) return;
    try {
      await api.post(`/lab/results/${active.order_id}/dispatch`);
      toast.success("Dispatched to ordering doctor + patient portal");
      load(); setActive(null);
    } catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
  };

  return (
    <div className="space-y-6 fade-up" data-testid="lab-entry-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Result Entry & Verification</h1>
        <p className="text-sm text-slate-500 mt-1">Enter test results · verify · dispatch to doctor & patient portal</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[360px,1fr] gap-6">
        <Card className="p-4 bg-white h-fit max-h-[80vh] overflow-y-auto">
          <h3 className="font-outfit font-medium mb-3">Open Orders</h3>
          <div className="space-y-1.5">
            {rows.filter(r=>r.status !== "Dispatched").map((r) => (
              <button key={r.id} onClick={()=>select(r)} className={`w-full text-left p-3 rounded-lg border transition-all ${active?.order_id === r.order_id ? "bg-teal-50 border-teal-300" : "border-slate-200 hover:bg-slate-50"}`} data-testid={`lab-order-${r.order_id}`}>
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs">{r.order_id}</span>
                  <Badge variant="outline" className={r.status === "Verified" ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-slate-100 text-slate-700 border-slate-200"}>{r.status}</Badge>
                </div>
                <div className="text-sm font-medium mt-1">{r.test} · <span className="text-slate-700">{r.patient_name}</span></div>
                <div className="text-xs text-slate-500 mt-0.5"><span className="font-mono">{r.patient_uhid}</span> · AI: <span className={r.ai_triage === "Normal" ? "text-emerald-700" : "text-rose-700"}>{r.ai_triage}</span></div>
              </button>
            ))}
          </div>
        </Card>

        {active ? (
          <Card className="p-5 bg-white" data-testid="lab-entry-form">
            <div className="flex items-start justify-between mb-4">
              <div>
                <div className="text-xs font-mono text-slate-500">{active.order_id}</div>
                <h2 className="font-outfit text-2xl font-semibold mt-1">{active.test}</h2>
                <div className="text-sm text-slate-600 mt-1">{active.patient_name} · <span className="font-mono">{active.patient_uhid}</span></div>
              </div>
              <Badge variant="outline" className={active.urgency === "high" ? "bg-rose-600 text-white border-rose-600 hover:bg-rose-700" : "bg-amber-100 text-amber-900 border-amber-200"}>
                {active.urgency} urgency
              </Badge>
            </div>

            <div className="space-y-4">
              <div>
                <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold">Findings</label>
                <Textarea value={findings} onChange={(e)=>setFindings(e.target.value)} placeholder="Describe technical observations…" className="mt-1.5 min-h-[140px]" data-testid="findings-input" />
              </div>
              <div>
                <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold">Impression / Conclusion</label>
                <Textarea value={impression} onChange={(e)=>setImpression(e.target.value)} placeholder="Clinical interpretation…" className="mt-1.5 min-h-[100px]" data-testid="impression-input" />
              </div>
            </div>

            <div className="flex gap-2 mt-5 pt-4 border-t border-slate-200">
              <Button onClick={()=>save(false)} disabled={busy} variant="outline" data-testid="save-draft">Save Draft</Button>
              <Button onClick={()=>save(true)} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="verify-result">
                {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <CheckCircle2 className="w-4 h-4 mr-2" />} Verify
              </Button>
              {active.status === "Verified" && (
                <Button onClick={dispatch} className="bg-slate-900 hover:bg-slate-800 text-white" data-testid="dispatch-result">
                  <Send className="w-4 h-4 mr-2" /> Dispatch
                </Button>
              )}
            </div>
          </Card>
        ) : (
          <Card className="p-12 text-center text-slate-500"><FlaskConical className="w-10 h-10 mx-auto mb-2 text-slate-300" />Select an order to enter results</Card>
        )}
      </div>
    </div>
  );
}
