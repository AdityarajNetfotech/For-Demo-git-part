import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip } from "recharts";
import { Sparkles, Stethoscope, FileText, CheckCircle2, Loader2, FlaskConical, Pill, Lock, Activity, Radio } from "lucide-react";
import { toast } from "sonner";
import { useTranslation } from "react-i18next";

const TEST_OPTIONS = ["CBC", "LFT", "KFT", "Lipid Profile", "ECG", "Echo", "Stress Test", "CT Brain", "MRI Spine", "Chest X-Ray", "USG Abdomen"];
const URGENCY_OPTIONS = ["low", "medium", "high"];

export default function OPDWorkbench() {
  const { t } = useTranslation();
  const [queue, setQueue] = useState([]);
  const [active, setActive] = useState(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [vitalsHistory, setVitalsHistory] = useState([]);
  const [orderOpen, setOrderOpen] = useState(false);
  const [rxOpen, setRxOpen] = useState(false);
  const [order, setOrder] = useState({ test: "CBC", urgency: "low", notes: "" });
  const [rx, setRx] = useState({ drug: "", dose: "", frequency: "1-0-1", duration_days: 7 });
  const [liveMonitor, setLiveMonitor] = useState(false);
  const [simBusy, setSimBusy] = useState(false);

  const load = () => api.get("/opd/queue").then((r) => {
    setQueue(r.data);
    if (!active && r.data.length) setActive(r.data[0]);
  });

  useEffect(() => {
    load();
    const onChange = () => { setActive(null); load(); };
    window.addEventListener("hms:hospital-changed", onChange);
    return () => window.removeEventListener("hms:hospital-changed", onChange);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Fetch initial vitals on patient change
  useEffect(() => {
    if (!active?.patient_id) { setVitalsHistory([]); return; }
    api.get(`/patients/${active.patient_id}/vitals`).then((r) => {
      const rows = (r.data || []).slice(0, 8).reverse().map((v) => ({
        t: (v.ts || "").slice(11, 16),
        hr: v.hr, bp: v.bp_sys, spo2: v.spo2,
        source: v.source || "manual",
      }));
      setVitalsHistory(rows);
    }).catch(() => setVitalsHistory([]));
  }, [active?.patient_id]);

  // Subscribe to WS vitals stream — replaces 5s polling
  useEffect(() => {
    if (!liveMonitor || !active?.patient_id) return;
    const token = localStorage.getItem("hms_token");
    const hid = localStorage.getItem("hms_hospital_id") || "";
    const wsUrl = process.env.REACT_APP_BACKEND_URL.replace(/^http/, "ws") +
      `/api/ws/alerts?token=${token}` + (hid ? `&hospital_id=${encodeURIComponent(hid)}` : "");
    let ws;
    try {
      ws = new WebSocket(wsUrl);
      ws.onmessage = (e) => {
        try {
          const v = JSON.parse(e.data);
          if (v?.type !== "vitals" || v.patient_id !== active.patient_id) return;
          setVitalsHistory((prev) => {
            const row = { t: (v.ts || "").slice(11, 16), hr: v.hr, bp: v.bp_sys, spo2: v.spo2, source: v.source || "iot" };
            return [...prev.slice(-7), row];
          });
        } catch { /* ignore */ }
      };
    } catch { /* ignore */ }
    return () => { try { ws && ws.close(); } catch { /* ignore */ } };
  }, [liveMonitor, active?.patient_id]);

  const startSimulator = async () => {
    if (!active?.patient_id) return;
    setSimBusy(true);
    try {
      const { data } = await api.post(`/iot/simulate/${active.patient_id}`, { duration_seconds: 30, interval_seconds: 5, abnormal: false });
      toast.success(`IoT simulator started — ${data.iterations} readings every ${data.interval_seconds}s`);
      setLiveMonitor(true);  // auto-enable live polling
    } catch {
      toast.error("Simulator failed to start");
    } finally {
      setSimBusy(false);
    }
  };

  const updateField = (k, v) => setActive((a) => ({ ...a, [k]: v }));

  const generateSOAP = async () => {
    if (!active) return;
    setBusy(true);
    try {
      const { data } = await api.post("/opd/soap-generate", {
        patient_id: active.patient_id,
        chief_complaint: active.chief_complaint,
        vitals: active.vitals,
        history: "",
      });
      setActive((a) => ({
        ...a,
        soap_subjective: data.subjective,
        soap_objective: data.objective,
        soap_assessment: data.assessment,
        soap_plan: data.plan,
      }));
      toast.success(`SOAP generated · ${data.model}`);
    } catch {
      toast.error("AI generation failed");
    } finally {
      setBusy(false);
    }
  };

  const saveDraft = async () => {
    if (!active) return;
    setSaving(true);
    try {
      await api.put(`/opd/visits/${active.id}`, {
        soap_subjective: active.soap_subjective,
        soap_objective: active.soap_objective,
        soap_assessment: active.soap_assessment,
        soap_plan: active.soap_plan,
        status: "In Consult",
      });
      toast.success("SOAP draft saved");
      load();
    } catch {
      toast.error("Save failed");
    } finally {
      setSaving(false);
    }
  };

  const signSOAP = async () => {
    if (!active) return;
    setSaving(true);
    try {
      // first save the draft so server has the latest text
      await api.put(`/opd/visits/${active.id}`, {
        soap_subjective: active.soap_subjective,
        soap_objective: active.soap_objective,
        soap_assessment: active.soap_assessment,
        soap_plan: active.soap_plan,
      });
      // then sign — locks SOAP
      const { data } = await api.post(`/opd/visits/${active.id}/sign`);
      toast.success(`SOAP signed by ${data.soap_signed_by}`);
      setActive(data);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Sign failed");
    } finally {
      setSaving(false);
    }
  };

  const submitOrder = async () => {
    if (!active) return;
    try {
      await api.post("/lab/orders", {
        patient_id: active.patient_id,
        test: order.test,
        urgency: order.urgency,
        notes: order.notes,
      });
      toast.success(`Lab order placed · ${order.test}`);
      setOrderOpen(false);
      setOrder({ test: "CBC", urgency: "low", notes: "" });
    } catch {
      toast.error("Order failed");
    }
  };

  const submitRx = async () => {
    if (!active || !rx.drug || !rx.dose) {
      toast.error("Drug and dose are required");
      return;
    }
    try {
      await api.post(`/patients/${active.patient_id}/prescriptions`, rx);
      toast.success(`Rx issued · ${rx.drug}`);
      setRxOpen(false);
      setRx({ drug: "", dose: "", frequency: "1-0-1", duration_days: 7 });
    } catch {
      toast.error("Rx failed");
    }
  };

  const isSigned = !!active?.soap_signed_at;

  return (
    <div className="space-y-6 fade-up" data-testid="opd-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("opd.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("opd.subtitle")}</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[320px,1fr] gap-6">
        <Card className="p-4 bg-white h-fit" data-testid="opd-queue">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-outfit font-medium text-slate-900">{t("opd.queue_today")}</h3>
            <Badge className="bg-teal-50 text-teal-700 border-teal-200" variant="outline">{queue.length}</Badge>
          </div>
          <div className="space-y-1.5 max-h-[70vh] overflow-y-auto">
            {queue.map((v) => (
              <button
                key={v.id}
                onClick={() => setActive(v)}
                data-testid={`queue-item-${v.queue_no}`}
                className={`w-full text-left p-3 rounded-lg border transition-all ${
                  active?.id === v.id ? "bg-teal-50 border-teal-300" : "border-slate-200 hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold tabular text-slate-500">#{v.queue_no}</span>
                  <Badge variant="outline" className={
                    v.status === "In Consult" ? "bg-amber-50 text-amber-800 border-amber-200" :
                    v.status === "Completed" ? "bg-emerald-50 text-emerald-700 border-emerald-200" :
                    "bg-sky-50 text-sky-700 border-sky-200"
                  }>{v.status}</Badge>
                </div>
                <div className="font-medium text-slate-900 text-sm mt-1">{v.patient_name}</div>
                <div className="text-xs text-slate-500 mt-0.5 line-clamp-1">{v.chief_complaint}</div>
              </button>
            ))}
          </div>
        </Card>

        {active ? (
          <div className="space-y-5" data-testid="opd-workbench">
            <Card className="p-5 bg-white">
              <div className="flex items-start justify-between flex-wrap gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-slate-500">{active.patient_uhid}</span>
                    <Badge variant="outline" className="bg-slate-100 text-slate-700 border-slate-200">Queue #{active.queue_no}</Badge>
                    {isSigned && (
                      <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200" data-testid="signed-badge">
                        <Lock className="w-3 h-3 mr-1" />{t("opd.signed")}
                      </Badge>
                    )}
                  </div>
                  <h2 className="font-outfit text-2xl font-semibold text-slate-900 mt-1">{active.patient_name}</h2>
                  <p className="text-sm text-slate-600 mt-1"><Stethoscope className="w-3.5 h-3.5 inline mr-1.5" />{active.chief_complaint}</p>
                </div>
                <div className="flex gap-3 text-sm">
                  {[
                    { l: "BP",   v: active.vitals.bp,             c: "text-sky-700" },
                    { l: "HR",   v: active.vitals.hr,             c: "text-rose-700" },
                    { l: "Temp", v: `${active.vitals.temp}°F`,    c: "text-amber-700" },
                    { l: "SpO₂", v: `${active.vitals.spo2}%`,     c: "text-emerald-700" },
                  ].map((x) => (
                    <div key={x.l} className="px-3 py-1.5 rounded-lg bg-slate-50 border border-slate-200">
                      <div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">{x.l}</div>
                      <div className={`font-outfit font-semibold tabular ${x.c}`}>{x.v}</div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-between mt-4">
                <div className="flex items-center gap-2">
                  <Activity className={`w-3.5 h-3.5 ${liveMonitor ? "text-emerald-600 animate-pulse" : "text-slate-400"}`} />
                  <span className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.vitals_trend")}</span>
                  {liveMonitor && <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200 text-xs"><Radio className="w-3 h-3 mr-1" />{t("opd.live")}</Badge>}
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant={liveMonitor ? "default" : "outline"} onClick={() => setLiveMonitor((v) => !v)} data-testid="live-monitor-toggle"
                    className={liveMonitor ? "bg-emerald-600 hover:bg-emerald-700 text-white h-7" : "h-7 text-xs"}>
                    {liveMonitor ? t("opd.stop_live") : t("opd.live_monitor")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={startSimulator} disabled={simBusy} className="h-7 text-xs" data-testid="simulate-bedside-btn">
                    {simBusy ? <Loader2 className="w-3 h-3 mr-1 animate-spin" /> : <Radio className="w-3 h-3 mr-1" />}
                    {t("opd.simulate_bedside")}
                  </Button>
                </div>
              </div>

              <div className="h-32 mt-2 -mx-2" data-testid="vitals-chart">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={vitalsHistory.length ? vitalsHistory : [{ t: "—", hr: active.vitals.hr, bp: 120 }]}>
                    <XAxis dataKey="t" tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                    <YAxis hide domain={['dataMin - 8', 'dataMax + 8']} />
                    <Tooltip />
                    <Line type="monotone" dataKey="hr" stroke="#e11d48" strokeWidth={2} dot={{ r: 3 }} name="HR" />
                    <Line type="monotone" dataKey="bp" stroke="#0284c7" strokeWidth={2} dot={{ r: 3 }} name="BP sys" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              {vitalsHistory.length === 0 && (
                <div className="text-xs text-slate-400 -mt-2 text-center">{t("opd.no_vitals")}</div>
              )}
            </Card>

            <Card className="p-5 bg-white" data-testid="soap-editor">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <FileText className="w-4 h-4 text-teal-600" />
                  <h3 className="font-outfit text-lg font-medium text-slate-900">{t("opd.soap_notes")}</h3>
                </div>
                <Button onClick={generateSOAP} disabled={busy || isSigned} className="bg-slate-900 hover:bg-slate-800 text-white" data-testid="generate-soap-btn">
                  {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Sparkles className="w-4 h-4 mr-2" />}
                  {t("opd.generate_ai")}
                </Button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {[
                  { k: "soap_subjective", label: t("opd.subjective"), color: "border-l-sky-500" },
                  { k: "soap_objective",  label: t("opd.objective"),  color: "border-l-teal-500" },
                  { k: "soap_assessment", label: t("opd.assessment"), color: "border-l-amber-500" },
                  { k: "soap_plan",       label: t("opd.plan"),       color: "border-l-emerald-500" },
                ].map((sec) => (
                  <div key={sec.k} className={`border-l-4 ${sec.color} pl-4`}>
                    <label className="block text-xs uppercase tracking-widest text-slate-600 font-semibold">{sec.label}</label>
                    <Textarea
                      value={active[sec.k] || ""}
                      onChange={(e) => updateField(sec.k, e.target.value)}
                      placeholder={`${sec.label}…`}
                      className="mt-1.5 min-h-[110px] text-sm"
                      disabled={isSigned}
                      data-testid={`soap-${sec.k}`}
                    />
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-3 mt-5">
                <Button onClick={signSOAP} disabled={saving || isSigned} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="sign-soap-btn">
                  {saving ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <CheckCircle2 className="w-4 h-4 mr-2" />}
                  {isSigned ? t("opd.signed") : t("opd.approve_sign")}
                </Button>
                <Button onClick={saveDraft} disabled={saving || isSigned} variant="outline" data-testid="save-draft-btn">
                  {t("opd.save_draft")}
                </Button>
                <Button onClick={() => setOrderOpen(true)} disabled={isSigned} variant="outline" data-testid="order-labs-btn">
                  <FlaskConical className="w-4 h-4 mr-2" />{t("opd.order_tests")}
                </Button>
                <Button onClick={() => setRxOpen(true)} disabled={isSigned} variant="outline" data-testid="prescribe-btn">
                  <Pill className="w-4 h-4 mr-2" />{t("opd.prescribe")}
                </Button>
              </div>
            </Card>
          </div>
        ) : (
          <Card className="p-12 text-center text-slate-500">{t("opd.select_patient")}</Card>
        )}
      </div>

      {/* Order Tests Dialog */}
      <Dialog open={orderOpen} onOpenChange={setOrderOpen}>
        <DialogContent data-testid="order-tests-dialog">
          <DialogHeader><DialogTitle>{t("opd.order_test_title")}</DialogTitle></DialogHeader>
          <div className="space-y-3">
            <div>
              <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.test")}</label>
              <Select value={order.test} onValueChange={(v) => setOrder((o) => ({ ...o, test: v }))}>
                <SelectTrigger data-testid="order-test-select"><SelectValue /></SelectTrigger>
                <SelectContent>{TEST_OPTIONS.map((tt) => <SelectItem key={tt} value={tt}>{tt}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.urgency")}</label>
              <Select value={order.urgency} onValueChange={(v) => setOrder((o) => ({ ...o, urgency: v }))}>
                <SelectTrigger data-testid="order-urgency-select"><SelectValue /></SelectTrigger>
                <SelectContent>{URGENCY_OPTIONS.map((u) => <SelectItem key={u} value={u}>{u.toUpperCase()}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.clinical_notes")}</label>
              <Textarea value={order.notes} onChange={(e) => setOrder((o) => ({ ...o, notes: e.target.value }))} placeholder="Suspect rule-out, relevant history…" data-testid="order-notes" />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOrderOpen(false)}>{t("common.cancel")}</Button>
            <Button onClick={submitOrder} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="submit-order-btn">{t("opd.place_order")}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Prescribe Dialog */}
      <Dialog open={rxOpen} onOpenChange={setRxOpen}>
        <DialogContent data-testid="prescribe-dialog">
          <DialogHeader><DialogTitle>{t("opd.new_rx")}</DialogTitle></DialogHeader>
          <div className="space-y-3">
            <div>
              <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.drug")}</label>
              <Input value={rx.drug} onChange={(e) => setRx((r) => ({ ...r, drug: e.target.value }))} placeholder="e.g. Amoxicillin" data-testid="rx-drug" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.dose")}</label>
                <Input value={rx.dose} onChange={(e) => setRx((r) => ({ ...r, dose: e.target.value }))} placeholder="500mg" data-testid="rx-dose" />
              </div>
              <div>
                <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.frequency")}</label>
                <Input value={rx.frequency} onChange={(e) => setRx((r) => ({ ...r, frequency: e.target.value }))} placeholder="1-0-1" data-testid="rx-freq" />
              </div>
            </div>
            <div>
              <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("opd.duration_days")}</label>
              <Input type="number" value={rx.duration_days} onChange={(e) => setRx((r) => ({ ...r, duration_days: parseInt(e.target.value || "0") }))} data-testid="rx-duration" />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRxOpen(false)}>{t("common.cancel")}</Button>
            <Button onClick={submitRx} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="submit-rx-btn">{t("opd.issue_rx")}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
