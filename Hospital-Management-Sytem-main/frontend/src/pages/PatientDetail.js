import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { ArrowLeft, User, Phone, Heart, Pill, FileText, DollarSign, Calendar, Download, QrCode, BadgePlus, Share2, DownloadCloud, Building2, Bot, Pin } from "lucide-react";
import { API } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import AbhaGeneratorDialog from "@/components/AbhaGeneratorDialog";
import MedReconciliationDialog from "@/components/MedReconciliationDialog";
import { toast } from "sonner";

export default function PatientDetail() {
  const { pid } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [qrRx, setQrRx] = useState(null);
  const [qrUrl, setQrUrl] = useState(null);
  const [abdmCfg, setAbdmCfg] = useState(null);   // { abdm_enabled, abdm_environment }
  const [abhaOpen, setAbhaOpen] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [pullOpen, setPullOpen] = useState(false);
  const [pullResult, setPullResult] = useState(null);
  const [pulling, setPulling] = useState(false);
  const [externalRecords, setExternalRecords] = useState(null);  // {total, sources, records[], consent_count}
  const [externalFilter, setExternalFilter] = useState("All");
  const [externalLoading, setExternalLoading] = useState(false);
  const [medReconOpen, setMedReconOpen] = useState(false);

  const latestVisit = data?.visits?.[0] || null;
  const pinExternal = async (rec) => {
    if (!latestVisit) return toast.error("No active OPD visit to pin to");
    try {
      await api.post(`/opd/visits/${latestVisit.id}/pin-external`, {
        record_id: rec.record_id,
        record_type: rec.record_type,
        source_hospital: rec.source_hospital,
        source_hfr: rec.source_hfr,
        summary: rec.summary,
        issued_at: rec.issued_at,
        consent_id: rec.consent_id,
      });
      toast.success(`Pinned to visit ${latestVisit.id.slice(0, 8)}`);
      // Refresh timeline so the OPD Visits tab shows pinned context
      api.get(`/patients/${pid}/timeline`).then((r) => setData(r.data));
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Pin failed");
    }
  };

  const loadExternalRecords = async () => {
    setExternalLoading(true);
    try {
      const { data: er } = await api.get(`/patients/${pid}/external-abdm-records`);
      setExternalRecords(er);
    } catch (e) {
      // silently ignore — ABDM may not be enabled
    } finally { setExternalLoading(false); }
  };

  useEffect(() => {
    api.get(`/patients/${pid}/timeline`)
      .then((r) => setData(r.data))
      .catch((e) => setError(e.response?.status === 403 ? "Access denied" : e.response?.status === 404 ? "Patient not found" : "Failed to load patient"));
  }, [pid]);

  // Load the patient's hospital ABDM config to know if ABDM is enabled + which mode
  useEffect(() => {
    const hid = data?.patient?.hospital_id;
    if (!hid) return;
    api.get(`/hospitals/${hid}/abdm`)
      .then((r) => setAbdmCfg(r.data))
      .catch(() => setAbdmCfg({ abdm_enabled: false }));
  }, [data?.patient?.hospital_id]);

  // Prefetch any previously-pulled external records so the "External · ABDM" tab badge
  // and content are available without an explicit user action.
  useEffect(() => {
    if (!pid || !abdmCfg?.abdm_enabled) return;
    loadExternalRecords();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid, abdmCfg?.abdm_enabled]);

  if (error) {
    return (
      <div className="space-y-6 fade-up" data-testid="patient-detail-error">
        <Link to="/patients" className="text-sm text-slate-500 hover:text-teal-700 inline-flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" /> Back to Registry
        </Link>
        <Card className="p-12 text-center">
          <div className="text-2xl font-outfit font-semibold text-slate-900 mb-2">{error}</div>
          <div className="text-sm text-slate-500">{error === "Access denied" ? "You don't have permission to view this patient's record." : "The patient could not be found in this hospital."}</div>
        </Card>
      </div>
    );
  }

  if (!data) return <div className="text-slate-500">Loading patient…</div>;
  const { patient: p, visits, prescriptions, claims, vitals_history } = data;

  const downloadDischargePdf = async () => {
    try {
      const resp = await fetch(`${API}/patients/${p.id}/discharge-summary.pdf`, {
        headers: { Authorization: `Bearer ${localStorage.getItem("hms_token")}` },
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener,noreferrer");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      // soft fail
    }
  };

  const exportFhir = async () => {
    try {
      const { data } = await api.get(`/patients/${p.id}/fhir`);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/fhir+json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `fhir-${p.uhid}.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      // soft fail
    }
  };

  const showQR = async (rx) => {
    setQrRx(rx);
    try {
      const resp = await fetch(`${API}/prescriptions/${rx.id}/qr`, {
        headers: { Authorization: `Bearer ${localStorage.getItem("hms_token")}` },
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      setQrUrl(URL.createObjectURL(blob));
    } catch (e) {
      setQrUrl(null);
    }
  };

  const closeQR = () => {
    if (qrUrl) URL.revokeObjectURL(qrUrl);
    setQrUrl(null);
    setQrRx(null);
  };

  const shareViaAbdm = async () => {
    setSharing(true);
    try {
      const { data: c } = await api.post("/abdm/records/share", {
        patient_uhid: data.patient.uhid,
        purpose: "CAREMGT",
        record_types: ["Prescription", "DiagnosticReport"],
        expires_in_days: 30,
      });
      toast.success(`Consent requested · ${c.id}`);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Share failed");
    } finally { setSharing(false); }
  };

  const pullFromAbdm = async () => {
    setPulling(true);
    try {
      const { data: c } = await api.post("/abdm/records/pull", {
        patient_uhid: data.patient.uhid,
        purpose: "CAREMGT",
        record_types: ["Prescription", "DiagnosticReport"],
      });
      setPullResult(c);
      setPullOpen(true);
      toast.success(`Pulled ${c.fetched_count} record${c.fetched_count !== 1 ? "s" : ""} from ${c.source_hospitals.length} hospital${c.source_hospitals.length !== 1 ? "s" : ""}`);
      loadExternalRecords();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Pull failed");
    } finally { setPulling(false); }
  };  const statusBadge = (s) =>
    s === "Admitted" ? "bg-sky-100 text-sky-800 border-sky-200" :
    s === "Discharged" ? "bg-slate-100 text-slate-700 border-slate-200" :
    s === "OPD" ? "bg-amber-100 text-amber-800 border-amber-200" :
                  "bg-emerald-100 text-emerald-800 border-emerald-200";

  return (
    <div className="space-y-6 fade-up" data-testid="patient-detail-page">
      <div>
        <Link to="/patients" className="text-sm text-slate-500 hover:text-teal-700 inline-flex items-center gap-1.5" data-testid="back-to-patients">
          <ArrowLeft className="w-4 h-4" /> Back to Registry
        </Link>
      </div>

      <div className="flex justify-end -mt-2 gap-2">
        <Button size="sm" variant="outline" onClick={downloadDischargePdf} data-testid="download-discharge-pdf-btn">
          <Download className="w-3.5 h-3.5 mr-1.5" />Discharge Summary PDF
        </Button>
        <Button size="sm" variant="outline" onClick={exportFhir} data-testid="export-fhir-btn">
          <Download className="w-3.5 h-3.5 mr-1.5" />Export FHIR R4
        </Button>
      </div>

      {/* Header card */}
      <Card className="p-6 bg-white" data-testid="patient-header">
        <div className="flex items-start justify-between flex-wrap gap-4">
          <div className="flex items-start gap-4">
            <div className="w-16 h-16 rounded-xl bg-gradient-to-br from-teal-500 to-sky-500 grid place-items-center text-white">
              <User className="w-7 h-7" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-500">{p.uhid}</span>
                <Badge variant="outline" className={statusBadge(p.status)}>{p.status}</Badge>
              </div>
              <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900 mt-1">{p.name}</h1>
              <div className="flex items-center gap-4 text-sm text-slate-600 mt-2 flex-wrap">
                <span className="tabular">{p.age} yrs · {p.gender}</span>
                <span>·</span>
                <span>{p.department}</span>
                <span>·</span>
                <span className="inline-flex items-center gap-1"><Phone className="w-3.5 h-3.5" /> {p.phone}</span>
              </div>
            </div>
          </div>
          <div className="flex flex-col gap-1.5 text-sm">
            <div className="flex items-center gap-2"><Heart className="w-3.5 h-3.5 text-rose-500" /><span className="text-slate-500">Blood Group</span><span className="font-semibold text-slate-900 tabular">{p.blood_group}</span></div>
            <div className="flex items-center gap-2"><FileText className="w-3.5 h-3.5 text-slate-500" /><span className="text-slate-500">Insurance</span><span className="font-medium text-slate-700">{p.insurance_provider}</span></div>
            <div className="flex items-center gap-2"><Calendar className="w-3.5 h-3.5 text-slate-500" /><span className="text-slate-500">Registered</span><span className="text-slate-700 tabular">{p.created_at?.slice(0,10)}</span></div>
          </div>
        </div>
        {p.allergies && p.allergies !== "None" && (
          <div className="mt-4 p-3 bg-amber-50 border border-amber-200 rounded-lg flex items-center gap-2 text-sm text-amber-900">
            <span className="font-semibold">Allergy alert:</span> {p.allergies}
          </div>
        )}

        {/* ABDM / ABHA section — only shown when hospital has ABDM enabled */}
        {abdmCfg?.abdm_enabled && (
          <div className="mt-4 p-4 rounded-lg border border-orange-200 bg-gradient-to-r from-orange-50 to-amber-50 flex items-center justify-between flex-wrap gap-3"
               data-testid="abha-section">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-md bg-orange-100 grid place-items-center text-orange-700">
                <Heart className="w-4 h-4" />
              </div>
              <div>
                <div className="text-xs uppercase tracking-widest text-orange-700 font-semibold">ABDM · ABHA</div>
                {p.abha_number ? (
                  <div className="mt-0.5">
                    <div className="font-mono text-sm font-semibold text-slate-900" data-testid="abha-number">{p.abha_number}</div>
                    {p.abha_address && (
                      <div className="text-xs text-slate-500 font-mono" data-testid="abha-address">{p.abha_address}</div>
                    )}
                  </div>
                ) : (
                  <div className="text-sm text-slate-600 mt-0.5">Not linked yet — issue an ABHA to enable nationwide record exchange.</div>
                )}
              </div>
            </div>
            <div className="flex gap-2">
              {p.abha_number ? (
                <>
                  <Button size="sm" variant="outline" onClick={pullFromAbdm} disabled={pulling}
                          className="border-orange-200 text-orange-700 hover:bg-orange-100"
                          data-testid="abha-pull-btn">
                    <DownloadCloud className="w-3.5 h-3.5 mr-1.5" />{pulling ? "Pulling…" : "Pull from ABDM"}
                  </Button>
                  <Button size="sm" variant="outline" onClick={shareViaAbdm} disabled={sharing} data-testid="abha-share-btn">
                    <Share2 className="w-3.5 h-3.5 mr-1.5" />{sharing ? "Requesting…" : "Share via consent"}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => setAbhaOpen(true)} data-testid="abha-relink-btn">
                    Re-link
                  </Button>
                </>
              ) : (
                <Button size="sm" className="bg-orange-600 hover:bg-orange-700 text-white"
                        onClick={() => setAbhaOpen(true)} data-testid="abha-generate-btn">
                  <BadgePlus className="w-3.5 h-3.5 mr-1.5" />Generate ABHA
                </Button>
              )}
            </div>
          </div>
        )}
      </Card>

      {/* Vitals chart */}
      <Card className="p-5 bg-white" data-testid="vitals-history">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="font-outfit text-lg font-medium text-slate-900">Vitals — Past 7 Days</h3>
            <p className="text-xs text-slate-500 mt-0.5">BP systolic · Heart rate</p>
          </div>
        </div>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={vitals_history}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
              <Tooltip />
              <Line type="monotone" dataKey="bp_sys" stroke="#0284c7" strokeWidth={2.5} dot={{ r: 3 }} name="BP sys" />
              <Line type="monotone" dataKey="hr" stroke="#e11d48" strokeWidth={2.5} dot={{ r: 3 }} name="HR" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Card>

      {/* Tabs */}
      <Tabs defaultValue="visits" className="w-full">
        <TabsList className="bg-slate-100" data-testid="patient-tabs">
          <TabsTrigger value="visits" data-testid="tab-visits">OPD Visits ({visits.length})</TabsTrigger>
          <TabsTrigger value="prescriptions" data-testid="tab-prescriptions">Prescriptions ({prescriptions.length})</TabsTrigger>
          <TabsTrigger value="billing" data-testid="tab-billing">Billing ({claims.length})</TabsTrigger>
          {abdmCfg?.abdm_enabled && (
            <TabsTrigger value="external" data-testid="tab-external-abdm" className="data-[state=active]:bg-orange-50 data-[state=active]:text-orange-800">
              <Heart className="w-3.5 h-3.5 mr-1.5" />External · ABDM
              {externalRecords?.total > 0 && (
                <Badge variant="outline" className="ml-2 bg-orange-100 text-orange-800 border-orange-200 text-[10px] px-1.5 py-0">
                  {externalRecords.total}
                </Badge>
              )}
            </TabsTrigger>
          )}
        </TabsList>

        <TabsContent value="visits" className="mt-4">
          <Card className="p-5 bg-white">
            {visits.length === 0 ? (
              <div className="text-center py-8 text-slate-500 text-sm">No OPD visits recorded yet.</div>
            ) : (
              <div className="space-y-3">
                {visits.map((v) => (
                  <div key={v.id} className="border border-slate-200 rounded-lg p-4" data-testid={`visit-${v.id}`}>
                    <div className="flex items-center justify-between flex-wrap gap-2">
                      <div className="font-medium text-slate-900">{v.chief_complaint}</div>
                      <Badge variant="outline" className="bg-slate-50 text-slate-700">{v.status}</Badge>
                    </div>
                    <div className="text-xs text-slate-500 mt-1 tabular">{v.created_at?.slice(0,16).replace("T", " ")}</div>
                    {v.soap_assessment && (
                      <div className="mt-3 p-3 bg-slate-50 rounded text-sm text-slate-700">
                        <span className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Assessment</span>
                        <div className="mt-1">{v.soap_assessment}</div>
                      </div>
                    )}
                    {v.pinned_external_records?.length > 0 && (
                      <div className="mt-3 p-3 bg-orange-50 border border-orange-200 rounded" data-testid={`pinned-records-${v.id}`}>
                        <span className="text-xs uppercase tracking-widest text-orange-700 font-semibold flex items-center gap-1">
                          <Pin className="w-3 h-3" />Prior context · ABDM ({v.pinned_external_records.length})
                        </span>
                        <div className="mt-2 space-y-1.5">
                          {v.pinned_external_records.map((pr) => (
                            <div key={pr.record_id} className="text-xs text-slate-700 flex items-start gap-2"
                                 data-testid={`pinned-record-${pr.record_id}`}>
                              <Badge variant="outline" className="bg-white text-slate-700 text-[10px] flex-shrink-0">
                                {pr.record_type}
                              </Badge>
                              <div className="flex-1 min-w-0">
                                <span className="font-medium">{pr.source_hospital}</span>
                                <span className="text-slate-500"> · {pr.summary}</span>
                              </div>
                              <span className="text-[10px] text-slate-400 tabular flex-shrink-0">{pr.issued_at?.slice(0, 10)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </TabsContent>

        <TabsContent value="prescriptions" className="mt-4">
          <Card className="p-5 bg-white">
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="prescriptions-table">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                    <th className="py-3 pr-4 font-semibold">RX ID</th>
                    <th className="py-3 pr-4 font-semibold">Drug</th>
                    <th className="py-3 pr-4 font-semibold">Dose</th>
                    <th className="py-3 pr-4 font-semibold">Frequency</th>
                    <th className="py-3 pr-4 font-semibold">Duration</th>
                    <th className="py-3 pr-4 font-semibold">Doctor</th>
                    <th className="py-3 pr-4 font-semibold">Date</th>
                    <th className="py-3 pr-4 font-semibold">QR</th>
                  </tr>
                </thead>
                <tbody>
                  {prescriptions.map((rx) => (
                    <tr key={rx.id} className="border-b border-slate-100 hover:bg-slate-50">
                      <td className="py-3 pr-4 font-mono text-xs">{rx.id}</td>
                      <td className="py-3 pr-4 font-medium text-slate-900 inline-flex items-center gap-1.5"><Pill className="w-3.5 h-3.5 text-teal-600" />{rx.drug}</td>
                      <td className="py-3 pr-4 tabular">{rx.dose}</td>
                      <td className="py-3 pr-4 font-mono text-xs">{rx.frequency}</td>
                      <td className="py-3 pr-4">{rx.duration}</td>
                      <td className="py-3 pr-4 text-slate-700">{rx.prescribed_by}</td>
                      <td className="py-3 pr-4 text-slate-500 tabular">{rx.date}</td>
                      <td className="py-3 pr-4">
                        <Button size="sm" variant="outline" onClick={() => showQR(rx)} data-testid={`show-qr-${rx.id}`}>
                          <QrCode className="w-3.5 h-3.5 mr-1.5" />Show
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </TabsContent>

        <TabsContent value="billing" className="mt-4">
          <Card className="p-5 bg-white">
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="claims-table">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                    <th className="py-3 pr-4 font-semibold">Claim</th>
                    <th className="py-3 pr-4 font-semibold">TPA</th>
                    <th className="py-3 pr-4 font-semibold">Amount</th>
                    <th className="py-3 pr-4 font-semibold">Status</th>
                    <th className="py-3 pr-4 font-semibold">Submitted</th>
                  </tr>
                </thead>
                <tbody>
                  {claims.map((c) => (
                    <tr key={c.id} className="border-b border-slate-100 hover:bg-slate-50">
                      <td className="py-3 pr-4 font-mono text-xs">{c.id}</td>
                      <td className="py-3 pr-4">{c.tpa}</td>
                      <td className="py-3 pr-4 tabular font-semibold inline-flex items-center gap-1"><DollarSign className="w-3 h-3" />{c.amount.toLocaleString()}</td>
                      <td className="py-3 pr-4">
                        <Badge variant="outline" className={
                          c.status === "Approved" ? "bg-emerald-50 text-emerald-800 border-emerald-200" :
                          c.status === "Pre-auth" ? "bg-sky-50 text-sky-700 border-sky-200" :
                          "bg-amber-50 text-amber-900 border-amber-200"
                        }>{c.status}</Badge>
                      </td>
                      <td className="py-3 pr-4 text-slate-500 tabular">{c.submitted}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </TabsContent>

        {abdmCfg?.abdm_enabled && (
          <TabsContent value="external" className="mt-4">
            <Card className="p-5 bg-white" data-testid="external-abdm-pane">
              {/* Header with source summary + filter */}
              <div className="flex items-center justify-between flex-wrap gap-3 mb-4">
                <div>
                  <div className="font-outfit text-lg font-medium text-slate-900 flex items-center gap-2">
                    <Heart className="w-4 h-4 text-orange-600" />
                    External Records via ABDM
                  </div>
                  <div className="text-xs text-slate-500 mt-1">
                    {externalLoading ? "Loading…" : externalRecords ? (
                      <>
                        {externalRecords.total} record{externalRecords.total !== 1 && "s"} pulled across {externalRecords.consent_count} consent{externalRecords.consent_count !== 1 && "s"} ·{" "}
                        {externalRecords.sources?.length || 0} hospital{externalRecords.sources?.length !== 1 && "s"}
                      </>
                    ) : "Click 'Pull from ABDM' above to fetch prior history."}
                  </div>
                </div>
                {externalRecords?.total > 0 && (
                  <div className="flex gap-1.5 flex-wrap items-center" data-testid="external-filter-row">
                    <Button
                      size="sm"
                      onClick={() => setMedReconOpen(true)}
                      className="bg-gradient-to-r from-orange-600 to-rose-600 hover:from-orange-700 hover:to-rose-700 text-white"
                      data-testid="medrecon-open-btn"
                    >
                      <Bot className="w-3.5 h-3.5 mr-1.5" />Reconcile Meds
                    </Button>
                    <div className="h-5 w-px bg-slate-200 mx-1" />
                    {["All", ...new Set(externalRecords.records.map((r) => r.record_type))].map((t) => (
                      <Button
                        key={t}
                        size="sm"
                        variant={externalFilter === t ? "default" : "outline"}
                        onClick={() => setExternalFilter(t)}
                        className={externalFilter === t ? "bg-orange-600 hover:bg-orange-700 text-white" : ""}
                        data-testid={`external-filter-${t.toLowerCase()}`}
                      >
                        {t}
                      </Button>
                    ))}
                  </div>
                )}
              </div>

              {externalRecords?.sources?.length > 0 && (
                <div className="mb-4 flex gap-2 flex-wrap" data-testid="external-source-chips">
                  {externalRecords.sources.map((s) => (
                    <Badge key={s} variant="outline" className="bg-slate-50 text-slate-700 border-slate-200">
                      <Building2 className="w-2.5 h-2.5 mr-1" />{s}
                    </Badge>
                  ))}
                </div>
              )}

              {externalLoading ? (
                <div className="text-sm text-slate-500 text-center py-10">Loading external records…</div>
              ) : !externalRecords?.records?.length ? (
                <div className="text-center py-10" data-testid="external-empty">
                  <Heart className="w-10 h-10 text-slate-300 mx-auto mb-3" />
                  <div className="font-medium text-slate-700">No external records yet</div>
                  <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                    Use the "Pull from ABDM" button at the top to request this patient's prior visits, prescriptions and lab reports from other ABDM-participating hospitals.
                  </p>
                </div>
              ) : (
                <div className="space-y-2">
                  {externalRecords.records
                    .filter((r) => externalFilter === "All" || r.record_type === externalFilter)
                    .map((rec) => (
                      <div key={`${rec.consent_id}-${rec.record_id}`}
                           className="border border-slate-200 rounded-lg p-4 hover:border-orange-200 hover:bg-orange-50/30 transition-colors"
                           data-testid={`external-record-${rec.record_id}`}>
                        <div className="flex items-start justify-between flex-wrap gap-2">
                          <div className="flex items-start gap-3">
                            <div className="w-8 h-8 rounded-md bg-orange-100 grid place-items-center text-orange-700 flex-shrink-0">
                              {rec.record_type === "Prescription" ? <Pill className="w-3.5 h-3.5" /> : <FileText className="w-3.5 h-3.5" />}
                            </div>
                            <div>
                              <div className="font-medium text-slate-900 flex items-center gap-2 flex-wrap">
                                {rec.record_type}
                                <Badge variant="outline" className="bg-orange-50 text-orange-800 border-orange-200 text-[10px]">
                                  <Building2 className="w-2.5 h-2.5 mr-1" />{rec.source_hospital}
                                </Badge>
                              </div>
                              <div className="text-sm text-slate-700 mt-1">{rec.summary}</div>
                              <div className="text-[11px] text-slate-500 mt-1.5 tabular flex items-center gap-2 flex-wrap">
                                <span>Issued {rec.issued_at?.slice(0, 10)}</span>
                                <span className="text-slate-300">·</span>
                                <span>HFR <span className="font-mono">{rec.source_hfr}</span></span>
                                <span className="text-slate-300">·</span>
                                <span>Consent <span className="font-mono">{rec.consent_id}</span></span>
                              </div>
                            </div>
                          </div>
                          <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px]">
                            {rec.consent_status}
                          </Badge>
                        </div>
                        {latestVisit && (
                          <div className="mt-2 pt-2 border-t border-slate-100 flex justify-end">
                            <Button
                              size="sm" variant="ghost"
                              onClick={() => pinExternal(rec)}
                              className="text-orange-700 hover:bg-orange-50 h-7 text-xs"
                              data-testid={`pin-external-${rec.record_id}`}
                            >
                              <Pin className="w-3 h-3 mr-1" />Pin to current visit
                            </Button>
                          </div>
                        )}
                      </div>
                    ))}
                </div>
              )}
            </Card>
          </TabsContent>
        )}
      </Tabs>

      {/* QR dialog */}
      <Dialog open={!!qrRx} onOpenChange={(o) => { if (!o) closeQR(); }}>
        <DialogContent className="max-w-sm" data-testid="qr-dialog">
          <DialogHeader>
            <DialogTitle>ePrescription QR · {qrRx?.id}</DialogTitle>
            <DialogDescription className="text-xs text-slate-500">
              Show this QR to the pharmacist · signed · valid 7 days.
            </DialogDescription>
          </DialogHeader>
          <div className="text-center space-y-3">
            {qrUrl ? (
              <img src={qrUrl} alt="Rx QR" className="mx-auto rounded-lg border border-slate-200" data-testid="qr-image" />
            ) : (
              <div className="text-sm text-slate-500 py-10">Loading QR…</div>
            )}
            <div className="text-xs text-slate-500">
              <div className="font-medium text-slate-700">{qrRx?.drug} · {qrRx?.dose}</div>
              <div className="mt-1">Show this QR to the pharmacist · Signed · Valid 7 days</div>
            </div>
          </div>
        </DialogContent>
      </Dialog>
      {/* ABHA generator / linker */}
      <AbhaGeneratorDialog
        open={abhaOpen}
        onOpenChange={setAbhaOpen}
        patient={data.patient}
        mode={abdmCfg?.abdm_environment || "sandbox"}
        onSuccess={() => api.get(`/patients/${pid}/timeline`).then((r) => setData(r.data))}
      />

      {/* Pull-from-ABDM result */}
      <Dialog open={pullOpen} onOpenChange={setPullOpen}>
        <DialogContent className="max-w-xl max-h-[80vh] overflow-y-auto" data-testid="pull-result-dialog">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <DownloadCloud className="w-4 h-4 text-orange-600" />
              ABDM Records · {pullResult?.fetched_count || 0} fetched
            </DialogTitle>
            <DialogDescription className="text-xs text-slate-500">
              Records pulled from ABDM-participating hospitals under consent <span className="font-mono">{pullResult?.id}</span>.
            </DialogDescription>
          </DialogHeader>
          <div className="mt-2 space-y-2">
            <div className="text-xs text-slate-500">
              Consent <span className="font-mono">{pullResult?.id}</span> ·{" "}
              from {pullResult?.source_hospitals?.length || 0} ABDM-participating hospital(s)
            </div>
            {(pullResult?.fetched_records || []).map((rec) => (
              <Card key={rec.record_id} className="p-3 bg-white" data-testid={`pulled-record-${rec.record_id}`}>
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="font-medium text-slate-900 text-sm flex items-center gap-1.5">
                    <FileText className="w-3.5 h-3.5 text-slate-500" />{rec.record_type}
                  </div>
                  <Badge variant="outline" className="bg-slate-50 text-slate-700 font-mono text-[10px]">
                    <Building2 className="w-2.5 h-2.5 mr-1" />{rec.source_hospital}
                  </Badge>
                </div>
                <div className="text-xs text-slate-600 mt-1">{rec.summary}</div>
                <div className="text-[11px] text-slate-400 tabular mt-1">
                  Issued {rec.issued_at?.slice(0, 10)} · HFR {rec.source_hfr}
                </div>
              </Card>
            ))}
            {!pullResult?.fetched_records?.length && (
              <div className="text-sm text-slate-500 py-6 text-center">No records returned from the network.</div>
            )}
          </div>
        </DialogContent>
      </Dialog>
      {/* Med Reconciliation */}
      <MedReconciliationDialog
        open={medReconOpen}
        onOpenChange={setMedReconOpen}
        patientId={pid}
      />
    </div>
  );
}
