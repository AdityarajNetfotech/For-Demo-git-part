import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { HeartPulse, Save } from "lucide-react";
import { toast } from "sonner";
import { useTranslation } from "react-i18next";

export default function VitalsEntry() {
  const { t } = useTranslation();
  const [patients, setPatients] = useState([]);
  const [pid, setPid] = useState("");
  const [vitals, setVitals] = useState({ bp_sys:120, bp_dia:80, hr:75, temp:98.6, spo2:98, rr:16, notes:"" });
  const [history, setHistory] = useState([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api.get("/patients").then((r) => setPatients(r.data)); }, []);
  useEffect(() => {
    if (pid) api.get(`/patients/${pid}/vitals`).then((r) => setHistory(r.data));
    else setHistory([]);
  }, [pid]);

  const save = async () => {
    if (!pid) return toast.error(t("vitals.select_a_patient"));
    setBusy(true);
    try {
      await api.post(`/patients/${pid}/vitals`, {
        ...vitals,
        bp_sys: parseInt(vitals.bp_sys), bp_dia: parseInt(vitals.bp_dia),
        hr: parseInt(vitals.hr), spo2: parseInt(vitals.spo2), rr: parseInt(vitals.rr),
        temp: parseFloat(vitals.temp),
      });
      toast.success(t("vitals.recorded"));
      const r = await api.get(`/patients/${pid}/vitals`); setHistory(r.data);
    } catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
    finally { setBusy(false); }
  };

  const chartData = [...history].reverse().map((v) => ({
    t: v.ts.slice(11,16), bp: v.bp_sys, hr: v.hr,
  }));

  return (
    <div className="space-y-6 fade-up" data-testid="vitals-entry-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("vitals.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("vitals.subtitle")}</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="p-5">
          <Label>{t("vitals.select_patient")}</Label>
          <Select value={pid} onValueChange={setPid}>
            <SelectTrigger className="mt-1" data-testid="vitals-patient-select"><SelectValue placeholder={t("vitals.choose")} /></SelectTrigger>
            <SelectContent>{patients.slice(0,30).map(p=><SelectItem key={p.id} value={p.id}>{p.name} · {p.uhid}</SelectItem>)}</SelectContent>
          </Select>

          <div className="grid grid-cols-2 gap-3 mt-5">
            <div><Label>{t("vitals.bp_sys")}</Label><Input type="number" value={vitals.bp_sys} onChange={(e)=>setVitals({...vitals,bp_sys:e.target.value})} data-testid="vitals-bp-sys" /></div>
            <div><Label>{t("vitals.bp_dia")}</Label><Input type="number" value={vitals.bp_dia} onChange={(e)=>setVitals({...vitals,bp_dia:e.target.value})} data-testid="vitals-bp-dia" /></div>
            <div><Label>{t("vitals.hr")}</Label><Input type="number" value={vitals.hr} onChange={(e)=>setVitals({...vitals,hr:e.target.value})} data-testid="vitals-hr" /></div>
            <div><Label>{t("vitals.temp_f")}</Label><Input type="number" step="0.1" value={vitals.temp} onChange={(e)=>setVitals({...vitals,temp:e.target.value})} /></div>
            <div><Label>SpO₂ %</Label><Input type="number" value={vitals.spo2} onChange={(e)=>setVitals({...vitals,spo2:e.target.value})} /></div>
            <div><Label>{t("vitals.rr")}</Label><Input type="number" value={vitals.rr} onChange={(e)=>setVitals({...vitals,rr:e.target.value})} /></div>
            <div className="col-span-2"><Label>{t("vitals.notes")}</Label><Input value={vitals.notes} onChange={(e)=>setVitals({...vitals,notes:e.target.value})} /></div>
          </div>
          <Button onClick={save} disabled={busy || !pid} className="bg-teal-700 hover:bg-teal-800 text-white mt-5 w-full" data-testid="save-vitals">
            <Save className="w-4 h-4 mr-2" /> {t("vitals.record")}
          </Button>
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2 mb-3"><HeartPulse className="w-4 h-4 text-rose-600" /><h3 className="font-outfit text-lg font-medium">{t("vitals.recent")}</h3></div>
          {history.length === 0 ? <div className="text-sm text-slate-500 py-12 text-center">{t("vitals.no_data")}</div> : (
            <>
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="t" tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                    <Tooltip />
                    <Line type="monotone" dataKey="bp" stroke="#0284c7" strokeWidth={2} name="BP sys" />
                    <Line type="monotone" dataKey="hr" stroke="#e11d48" strokeWidth={2} name="HR" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-3 space-y-1.5 text-xs max-h-44 overflow-y-auto">
                {history.slice(0,8).map((v) => (
                  <div key={v.id} className="flex items-center justify-between py-1.5 border-b border-slate-100">
                    <span className="font-mono text-slate-500 tabular">{v.ts.slice(0,16).replace("T", " ")}</span>
                    <span className="text-slate-700 tabular">BP {v.bp_sys}/{v.bp_dia} · HR {v.hr} · SpO₂ {v.spo2}%</span>
                  </div>
                ))}
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
