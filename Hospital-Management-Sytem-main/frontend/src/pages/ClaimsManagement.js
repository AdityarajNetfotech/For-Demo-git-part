import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { Shield, Check, X, Clock, RefreshCw } from "lucide-react";
import { toast } from "sonner";

export default function ClaimsManagement() {
  const [rows, setRows] = useState([]);
  const [active, setActive] = useState(null);
  const [actionType, setActionType] = useState(null);
  const [reason, setReason] = useState("");

  const load = () => api.get("/claims").then((r) => setRows(r.data));
  useEffect(() => { load(); }, []);

  const submit = async () => {
    if (!active || !actionType) return;
    try {
      await api.put(`/claims/${active.id}/action`, { action: actionType, reason });
      toast.success(`Claim ${actionType}d`);
      setActive(null); setActionType(null); setReason("");
      load();
    } catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
  };

  const statusBadge = (s) =>
    s === "Approved" ? "bg-emerald-100 text-emerald-800 border-emerald-200" :
    s === "Rejected" ? "bg-rose-100 text-rose-800 border-rose-200" :
    s === "Pre-auth" ? "bg-sky-100 text-sky-800 border-sky-200" :
    s === "Appeal" ? "bg-violet-100 text-violet-800 border-violet-200" :
                     "bg-amber-100 text-amber-900 border-amber-200";

  const counts = rows.reduce((a, c) => ({ ...a, [c.status]: (a[c.status] || 0) + 1 }), {});
  const totalApprovedAmt = rows.filter(r=>r.status==="Approved").reduce((s,c)=>s+c.amount,0);
  const rejectionRate = rows.length ? ((counts.Rejected || 0) / rows.length * 100).toFixed(1) : "0.0";

  return (
    <div className="space-y-6 fade-up" data-testid="claims-mgmt-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Claims Management</h1>
        <p className="text-sm text-slate-500 mt-1">TPA workflows · pre-auth · appeals</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Pending</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-amber-700">{counts.Pending || 0}</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Approved (MTD)</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-emerald-700">${(totalApprovedAmt/1000).toFixed(1)}K</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Rejection Rate</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-rose-700">{rejectionRate}%</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Pre-auth</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-sky-700">{counts["Pre-auth"] || 0}</div></Card>
      </div>

      <Card className="p-5 bg-white">
        <div className="flex items-center gap-2 mb-3"><Shield className="w-4 h-4 text-teal-600" /><h3 className="font-outfit text-lg font-medium">Claims</h3></div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="claims-mgmt-table">
            <thead><tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
              <th className="py-3 pr-4 font-semibold">Claim</th><th className="py-3 pr-4 font-semibold">Patient</th><th className="py-3 pr-4 font-semibold">TPA</th><th className="py-3 pr-4 font-semibold">Amount</th><th className="py-3 pr-4 font-semibold">Submitted</th><th className="py-3 pr-4 font-semibold">Status</th><th className="py-3 pr-4 font-semibold">Action</th>
            </tr></thead>
            <tbody>{rows.map((c) => (
              <tr key={c.id} className="border-b border-slate-100 hover:bg-slate-50" data-testid={`claim-row-${c.id}`}>
                <td className="py-3 pr-4 font-mono text-xs">{c.id}</td>
                <td className="py-3 pr-4 font-medium text-slate-900">{c.patient_name}<div className="text-[11px] font-mono text-slate-500">{c.patient_uhid}</div></td>
                <td className="py-3 pr-4 text-slate-700">{c.tpa}</td>
                <td className="py-3 pr-4 tabular font-semibold">${c.amount.toLocaleString()}</td>
                <td className="py-3 pr-4 text-slate-500 tabular">{c.submitted}</td>
                <td className="py-3 pr-4"><Badge variant="outline" className={statusBadge(c.status)}>{c.status}</Badge></td>
                <td className="py-3 pr-4">
                  <div className="flex gap-1">
                    <Button size="sm" variant="outline" onClick={()=>{setActive(c); setActionType("approve");}} className="border-emerald-300 text-emerald-700 hover:bg-emerald-50" data-testid={`approve-${c.id}`}><Check className="w-3 h-3" /></Button>
                    <Button size="sm" variant="outline" onClick={()=>{setActive(c); setActionType("reject");}} className="border-rose-300 text-rose-700 hover:bg-rose-50" data-testid={`reject-${c.id}`}><X className="w-3 h-3" /></Button>
                    <Button size="sm" variant="outline" onClick={()=>{setActive(c); setActionType("preauth");}} className="border-sky-300 text-sky-700 hover:bg-sky-50" data-testid={`preauth-${c.id}`}><Clock className="w-3 h-3" /></Button>
                    {c.status === "Rejected" && <Button size="sm" variant="outline" onClick={()=>{setActive(c); setActionType("appeal");}} data-testid={`appeal-${c.id}`}><RefreshCw className="w-3 h-3" /></Button>}
                  </div>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </Card>

      <Dialog open={!!active} onOpenChange={(o)=>{if(!o){setActive(null);setActionType(null);setReason("");}}}>
        <DialogContent>
          <DialogHeader><DialogTitle>{actionType?.toUpperCase()} Claim {active?.id}</DialogTitle></DialogHeader>
          <div className="space-y-3 text-sm">
            <div className="bg-slate-50 p-3 rounded">{active?.patient_name} · {active?.tpa} · <span className="font-semibold">${active?.amount.toLocaleString()}</span></div>
            <div><label className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Reason / Notes</label><Textarea value={reason} onChange={(e)=>setReason(e.target.value)} className="mt-1" data-testid="action-reason" /></div>
          </div>
          <DialogFooter><Button onClick={submit} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="confirm-action">Confirm</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
