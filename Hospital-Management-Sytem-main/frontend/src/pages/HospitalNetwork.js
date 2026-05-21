import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Building2, Plus, Power, Trash2, Heart, ShieldCheck, AlertCircle } from "lucide-react";
import { toast } from "sonner";

const PLANS = ["Starter", "Professional", "Enterprise"];

const EMPTY = {
  name: "", city: "", beds: 100, doctors: 20, code: "", plan: "Professional",
  // ABDM
  abdm_enabled: false,
  hfr_id: "",
  hpr_id: "",
  abdm_environment: "sandbox",
  abdm_client_id: "",
  abdm_client_secret: "",
};

export default function HospitalNetwork() {
  const [hospitals, setHospitals] = useState([]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(EMPTY);

  const load = () => api.get("/hospitals").then((r) => setHospitals(r.data));
  useEffect(() => { load(); }, []);

  const submit = async () => {
    // Basic ABDM validation
    if (form.abdm_enabled) {
      if (form.hfr_id && !/^IN\d{10}$/.test(form.hfr_id)) {
        return toast.error("HFR ID must be 'IN' followed by 10 digits (e.g. IN0123456789)");
      }
      if (form.abdm_environment === "production" && (!form.abdm_client_id || !form.abdm_client_secret)) {
        return toast.error("Production ABDM requires client ID and secret");
      }
    }
    try {
      const payload = {
        ...form,
        beds: parseInt(form.beds),
        doctors: parseInt(form.doctors),
      };
      // Drop empty ABDM fields so they don't override existing
      if (!payload.abdm_enabled) {
        delete payload.hfr_id; delete payload.hpr_id;
        delete payload.abdm_client_id; delete payload.abdm_client_secret;
      } else {
        if (!payload.hfr_id) delete payload.hfr_id;
        if (!payload.hpr_id) delete payload.hpr_id;
        if (!payload.abdm_client_id) delete payload.abdm_client_id;
        if (!payload.abdm_client_secret) delete payload.abdm_client_secret;
      }
      await api.post("/hospitals", payload);
      toast.success(`Hospital provisioned${form.abdm_enabled ? " · ABDM enabled" : ""}`);
      setOpen(false);
      setForm(EMPTY);
      load();
    } catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
  };

  const toggleStatus = async (h) => {
    try {
      await api.put(`/hospitals/${h.id}`, { status: h.status === "active" ? "suspended" : "active" });
      toast.success(`${h.name} → ${h.status === "active" ? "Suspended" : "Activated"}`);
      load();
    } catch { toast.error("Failed"); }
  };

  const remove = async (h) => {
    if (!window.confirm(`Delete ${h.name}? This cannot be undone.`)) return;
    try { await api.delete(`/hospitals/${h.id}`); toast.success("Deleted"); load(); }
    catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
  };

  const abdmCount = hospitals.filter((h) => h.abdm_enabled).length;

  return (
    <div className="space-y-6 fade-up" data-testid="hospital-network-page">
      <div className="flex items-end justify-between flex-wrap gap-3">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Hospital Network</h1>
          <p className="text-sm text-slate-500 mt-1">
            {hospitals.length} hospitals · {hospitals.reduce((a,h)=>a+(h.beds||0),0).toLocaleString()} beds · {hospitals.reduce((a,h)=>a+(h.doctors||0),0)} doctors
            {abdmCount > 0 && <> · <span className="text-orange-700 font-medium">{abdmCount} ABDM-enabled</span></>}
          </p>
        </div>
        <Dialog open={open} onOpenChange={(v) => { setOpen(v); if (!v) setForm(EMPTY); }}>
          <DialogTrigger asChild>
            <Button className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="add-hospital-btn"><Plus className="w-4 h-4 mr-2" /> Provision Hospital</Button>
          </DialogTrigger>
          <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto" data-testid="hospital-dialog">
            <DialogHeader><DialogTitle>New Hospital Tenant</DialogTitle></DialogHeader>
            <div className="grid grid-cols-2 gap-3">
              <div className="col-span-2"><Label>Name</Label><Input value={form.name} onChange={(e)=>setForm({...form,name:e.target.value})} data-testid="form-name" /></div>
              <div><Label>City</Label><Input value={form.city} onChange={(e)=>setForm({...form,city:e.target.value})} data-testid="form-city" /></div>
              <div><Label>Code</Label><Input value={form.code} onChange={(e)=>setForm({...form,code:e.target.value.toUpperCase()})} placeholder="MERIDIAN-CCU" data-testid="form-code" /></div>
              <div><Label>Beds</Label><Input type="number" value={form.beds} onChange={(e)=>setForm({...form,beds:e.target.value})} /></div>
              <div><Label>Doctors</Label><Input type="number" value={form.doctors} onChange={(e)=>setForm({...form,doctors:e.target.value})} /></div>
              <div className="col-span-2"><Label>Plan</Label>
                <Select value={form.plan} onValueChange={(v)=>setForm({...form,plan:v})}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>{PLANS.map(p=><SelectItem key={p} value={p}>{p}</SelectItem>)}</SelectContent>
                </Select>
              </div>
            </div>

            {/* ABDM section */}
            <div className="mt-2 pt-4 border-t border-slate-200" data-testid="abdm-section">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <div className="w-7 h-7 rounded-md bg-orange-100 grid place-items-center text-orange-700">
                    <Heart className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="font-outfit font-semibold text-slate-900 text-sm">ABDM Integration</div>
                    <div className="text-[11px] text-slate-500">Ayushman Bharat Digital Mission · India</div>
                  </div>
                </div>
                <Switch
                  checked={form.abdm_enabled}
                  onCheckedChange={(v) => setForm({ ...form, abdm_enabled: v })}
                  className="data-[state=checked]:bg-orange-600"
                  data-testid="abdm-toggle"
                />
              </div>

              {form.abdm_enabled && (
                <div className="mt-4 space-y-3" data-testid="abdm-fields">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <Label>HFR ID <span className="text-xs text-slate-400 font-normal">(facility)</span></Label>
                      <Input
                        value={form.hfr_id}
                        onChange={(e) => setForm({ ...form, hfr_id: e.target.value.toUpperCase() })}
                        placeholder="IN0123456789"
                        className="font-mono"
                        data-testid="abdm-hfr"
                      />
                    </div>
                    <div>
                      <Label>HPR ID <span className="text-xs text-slate-400 font-normal">(admin)</span></Label>
                      <Input
                        value={form.hpr_id}
                        onChange={(e) => setForm({ ...form, hpr_id: e.target.value })}
                        placeholder="dr.name@hpr"
                        className="font-mono"
                        data-testid="abdm-hpr"
                      />
                    </div>
                  </div>

                  <div>
                    <Label>Environment</Label>
                    <Select value={form.abdm_environment} onValueChange={(v) => setForm({ ...form, abdm_environment: v })}>
                      <SelectTrigger data-testid="abdm-env"><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="sandbox">Sandbox · simulated ABHA</SelectItem>
                        <SelectItem value="production">Production · live ABDM gateway</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  {form.abdm_environment === "production" && (
                    <div className="grid grid-cols-2 gap-3 bg-amber-50 p-3 rounded-lg border border-amber-200" data-testid="abdm-prod-creds">
                      <div>
                        <Label>Client ID</Label>
                        <Input value={form.abdm_client_id} onChange={(e) => setForm({ ...form, abdm_client_id: e.target.value })} className="font-mono" data-testid="abdm-client-id" />
                      </div>
                      <div>
                        <Label>Client Secret</Label>
                        <Input type="password" value={form.abdm_client_secret} onChange={(e) => setForm({ ...form, abdm_client_secret: e.target.value })} className="font-mono" data-testid="abdm-client-secret" />
                      </div>
                      <div className="col-span-2 text-[11px] text-amber-900 flex items-start gap-1.5">
                        <AlertCircle className="w-3 h-3 mt-0.5 flex-shrink-0" />
                        Onboard your facility at <code className="font-mono mx-1">sandbox.abdm.gov.in/console</code> to get production credentials.
                      </div>
                    </div>
                  )}

                  <div className="bg-orange-50 border border-orange-200 rounded p-3 text-[11px] text-orange-900 flex items-start gap-2">
                    <ShieldCheck className="w-3.5 h-3.5 flex-shrink-0 mt-0.5" />
                    <div>
                      <div className="font-semibold mb-0.5">Enables</div>
                      <ul className="list-disc list-inside space-y-0.5">
                        <li>ABHA number generation + linking for patients</li>
                        <li>Consent-based prescription / lab report exchange</li>
                        <li>HFR & HPR registry verification</li>
                      </ul>
                    </div>
                  </div>
                </div>
              )}
            </div>

            <DialogFooter><Button onClick={submit} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="form-submit">Create</Button></DialogFooter>
          </DialogContent>
        </Dialog>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
        {hospitals.map((h) => (
          <Card key={h.id} className="p-5 bg-white" data-testid={`hospital-card-${h.id}`}>
            <div className="flex items-start justify-between">
              <div className="flex gap-3 items-start">
                <div className="w-10 h-10 rounded-lg bg-teal-50 grid place-items-center text-teal-700"><Building2 className="w-5 h-5" /></div>
                <div>
                  <div className="font-outfit text-lg font-semibold text-slate-900">{h.name}</div>
                  <div className="text-xs text-slate-500 mt-0.5">{h.city} · {h.code}</div>
                </div>
              </div>
              <div className="flex flex-col items-end gap-1">
                <Badge variant="outline" className={(h.status||"active")==="active" ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-rose-50 text-rose-800 border-rose-200"}>
                  {(h.status||"active")}
                </Badge>
                {h.abdm_enabled && (
                  <Badge variant="outline" className="bg-orange-50 text-orange-800 border-orange-200 text-[10px]" data-testid={`abdm-badge-${h.id}`}>
                    <Heart className="w-2.5 h-2.5 mr-1" />
                    ABDM · {h.abdm_environment || "sandbox"}
                  </Badge>
                )}
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3 mt-4">
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Beds</div><div className="font-outfit text-xl font-semibold tabular">{h.beds||0}</div></div>
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Occupancy</div><div className="font-outfit text-xl font-semibold tabular">{h.occupancy||0}%</div></div>
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Doctors</div><div className="font-outfit text-xl font-semibold tabular">{h.doctors||0}</div></div>
            </div>
            {h.abdm_enabled && h.hfr_id && (
              <div className="mt-3 text-[11px] text-slate-500 font-mono">HFR · {h.hfr_id}</div>
            )}
            <div className="flex items-center justify-between mt-4 pt-3 border-t border-slate-200">
              <Badge variant="outline" className="bg-slate-50 text-slate-700 border-slate-200">{h.plan || "Professional"}</Badge>
              <div className="flex gap-1">
                <Button size="sm" variant="ghost" onClick={()=>toggleStatus(h)} data-testid={`toggle-${h.id}`}><Power className="w-3.5 h-3.5" /></Button>
                <Button size="sm" variant="ghost" onClick={()=>remove(h)} data-testid={`delete-${h.id}`}><Trash2 className="w-3.5 h-3.5 text-rose-600" /></Button>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
