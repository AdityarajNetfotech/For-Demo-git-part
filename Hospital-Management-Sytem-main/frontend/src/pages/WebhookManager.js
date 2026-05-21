import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Webhook, Plus, Send, Trash2, Copy, AlertCircle, CheckCircle2, Sparkles, Activity } from "lucide-react";
import { toast } from "sonner";
import { Link } from "react-router-dom";

const ALL_EVENTS = ["patient.created", "prescription.created", "lab.dispatched", "ai.diagnosis.acknowledged"];

export default function WebhookManager() {
  const [hooks, setHooks] = useState([]);
  const [open, setOpen] = useState(false);
  const [newHook, setNewHook] = useState({ name: "", url: "", events: ["patient.created"] });
  const [createdSecret, setCreatedSecret] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = () => api.get("/webhooks").then((r) => setHooks(r.data));
  useEffect(() => { load(); }, []);

  const create = async () => {
    if (!newHook.name || !newHook.url) { toast.error("Name and URL are required"); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/webhooks", newHook);
      setCreatedSecret(data);
      setNewHook({ name: "", url: "", events: ["patient.created"] });
      load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Failed"); }
    finally { setBusy(false); }
  };

  const test = async (wid) => {
    try {
      const { data } = await api.post("/webhooks/test", { wid, event: "patient.created" });
      if (data.ok) toast.success(`Delivered · HTTP ${data.status_code}`);
      else toast.error(`Failed · ${data.status_code || data.error}`);
      load();
    } catch { toast.error("Test failed"); }
  };

  const remove = async (wid) => {
    if (!window.confirm("Delete this webhook?")) return;
    await api.delete(`/webhooks/${wid}`);
    toast.success("Webhook deleted");
    load();
  };

  const toggleEvent = (ev) => {
    setNewHook((h) => ({ ...h, events: h.events.includes(ev) ? h.events.filter(x => x !== ev) : [...h.events, ev] }));
  };

  return (
    <div className="space-y-6 fade-up" data-testid="webhooks-page">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">FHIR Outbound Webhooks</h1>
          <p className="text-sm text-slate-500 mt-1">Push patient/prescription/lab events to partner systems · HMAC-SHA256 signed</p>
        </div>
        <div className="flex gap-2">
          <Link to="/webhooks/onboard" data-testid="onboard-link">
            <Button variant="outline" className="border-teal-200 text-teal-700 hover:bg-teal-50">
              <Sparkles className="w-4 h-4 mr-2" />Partner Onboarding
            </Button>
          </Link>
          <Button onClick={() => setOpen(true)} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="new-webhook-btn">
            <Plus className="w-4 h-4 mr-2" />New Webhook
          </Button>
        </div>
      </div>

      <Card className="p-5 bg-white">
        {hooks.length === 0 ? (
          <div className="text-center py-12 text-slate-500">
            <Webhook className="w-10 h-10 mx-auto mb-3 text-slate-300" />
            <div className="font-medium">No webhooks registered</div>
            <div className="text-xs mt-1">Click "New Webhook" to subscribe partner systems to outbound events.</div>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {hooks.map((h) => (
              <div key={h.id} className="py-4 flex items-start justify-between gap-4" data-testid={`hook-row-${h.id}`}>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1.5 flex-wrap">
                    <span className="font-mono text-xs text-slate-500">{h.id}</span>
                    <span className="font-medium text-slate-900">{h.name}</span>
                    {h.active ? (
                      <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200">Active</Badge>
                    ) : (
                      <Badge variant="outline">Inactive</Badge>
                    )}
                  </div>
                  <div className="font-mono text-xs text-slate-600 break-all">{h.url}</div>
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {h.events.map((e) => (
                      <Badge key={e} variant="outline" className="bg-slate-50 text-slate-600 text-[10px] py-0">{e}</Badge>
                    ))}
                  </div>
                  <div className="flex gap-4 text-xs text-slate-500 mt-2">
                    <span>Deliveries: <span className="font-mono text-slate-700">{h.delivery_count}</span></span>
                    <span>Failures: <span className={`font-mono ${h.failure_count > 0 ? "text-rose-700" : "text-slate-700"}`}>{h.failure_count}</span></span>
                    {h.last_status_code && (
                      <span>Last: <Badge variant="outline" className={(h.last_status_code >= 200 && h.last_status_code < 300) ? "bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] py-0" : "bg-rose-50 text-rose-700 border-rose-200 text-[10px] py-0"}>{h.last_status_code}</Badge></span>
                    )}
                  </div>
                </div>
                <div className="flex flex-col gap-2 flex-shrink-0">
                  <Link to={`/webhooks/${h.id}/deliveries`} data-testid={`inspect-${h.id}`}>
                    <Button size="sm" variant="outline" className="w-full">
                      <Activity className="w-3.5 h-3.5 mr-1.5" />Inspect
                    </Button>
                  </Link>
                  <Button size="sm" variant="outline" onClick={() => test(h.id)} data-testid={`test-${h.id}`}>
                    <Send className="w-3.5 h-3.5 mr-1.5" />Test
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => remove(h.id)} data-testid={`delete-${h.id}`} className="text-rose-700 hover:bg-rose-50">
                    <Trash2 className="w-3.5 h-3.5 mr-1.5" />Delete
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent data-testid="new-webhook-dialog">
          <DialogHeader><DialogTitle>Register Outbound Webhook</DialogTitle></DialogHeader>
          <div className="space-y-3">
            <div>
              <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold">Name</label>
              <Input value={newHook.name} onChange={(e) => setNewHook((h) => ({ ...h, name: e.target.value }))} placeholder="Aurora Specialty Hospital - prod" data-testid="hook-name" />
            </div>
            <div>
              <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold">Endpoint URL</label>
              <Input value={newHook.url} onChange={(e) => setNewHook((h) => ({ ...h, url: e.target.value }))} placeholder="https://partner.example.com/api/fhir-events" data-testid="hook-url" />
            </div>
            <div>
              <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold mb-1.5 block">Events to subscribe</label>
              <div className="flex flex-wrap gap-2">
                {ALL_EVENTS.map((ev) => (
                  <button
                    key={ev}
                    type="button"
                    onClick={() => toggleEvent(ev)}
                    data-testid={`event-${ev}`}
                    className={`text-xs px-3 py-1.5 rounded border ${
                      newHook.events.includes(ev)
                        ? "bg-teal-700 border-teal-700 text-white"
                        : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
                    }`}
                  >{ev}</button>
                ))}
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button onClick={create} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="create-hook-btn">Register</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!createdSecret} onOpenChange={(o) => { if (!o) { setCreatedSecret(null); setOpen(false); } }}>
        <DialogContent className="max-w-lg" data-testid="webhook-secret-dialog">
          <DialogHeader><DialogTitle><AlertCircle className="w-5 h-5 inline-block text-amber-600 mr-2" />Save the signing secret now</DialogTitle></DialogHeader>
          <div className="space-y-3">
            <p className="text-sm text-slate-700">This is the only time the signing secret is shown. The partner system uses this with HMAC-SHA256 to verify the <code className="bg-slate-100 px-1 rounded">X-FHIR-Signature</code> header on every delivery.</p>
            <div className="p-3 bg-slate-50 rounded border border-slate-200 break-all">
              <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-1">Signing Secret</div>
              <div className="font-mono text-xs text-slate-900">{createdSecret?.signing_secret}</div>
            </div>
            <Button size="sm" variant="outline" onClick={() => { navigator.clipboard.writeText(createdSecret?.signing_secret || ""); toast.success("Copied"); }}>
              <Copy className="w-3.5 h-3.5 mr-1.5" />Copy
            </Button>
            <div className="pt-2 flex justify-end">
              <Button onClick={() => { setCreatedSecret(null); setOpen(false); }} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="secret-acknowledged-btn">
                <CheckCircle2 className="w-4 h-4 mr-2" />I've saved it
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
