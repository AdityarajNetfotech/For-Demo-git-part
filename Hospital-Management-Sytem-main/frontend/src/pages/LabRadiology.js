import { useEffect, useState, useRef } from "react";
import { api, API } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { FlaskConical, Brain, Activity, AlertTriangle, Upload, FileText, Paperclip, ExternalLink, Loader2, Eye, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { useTranslation } from "react-i18next";
import DicomViewer from "@/components/DicomViewer";

export default function LabRadiology() {
  const { t } = useTranslation();
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(null);
  const [attachments, setAttachments] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [viewerAtt, setViewerAtt] = useState(null); // DICOM attachment to view
  const fileRef = useRef(null);
  const [visionBusy, setVisionBusy] = useState({});
  const [ackOpen, setAckOpen] = useState(false);
  const [ackTarget, setAckTarget] = useState(null);
  const [ackForm, setAckForm] = useState({ note: "", agree: true });

  const runVision = async (orderId) => {
    setVisionBusy((b) => ({ ...b, [orderId]: true }));
    try {
      const { data } = await api.post(`/lab/results/${orderId}/run-vision`);
      const dx = data.ai_diagnosis;
      toast.success(`AI Vision · ${dx.urgency.toUpperCase()} · ${dx.top_finding.slice(0, 60)}`);
      load();
    } catch {
      toast.error("Diagnostic Vision failed");
    } finally {
      setVisionBusy((b) => ({ ...b, [orderId]: false }));
    }
  };

  const openAcknowledge = (row) => {
    setAckTarget(row);
    setAckForm({ note: "", agree: true });
    setAckOpen(true);
  };

  const submitAcknowledge = async () => {
    if (!ackTarget) return;
    try {
      await api.post(`/lab/results/${ackTarget.order_id}/ai-diagnosis/acknowledge`, ackForm);
      toast.success(`Signed off · ${ackTarget.order_id}`);
      setAckOpen(false);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Acknowledge failed");
    }
  };

  const load = () => api.get("/lab/results").then((r) => setRows(r.data.results));

  useEffect(() => {
    load();
    const onChange = () => load();
    window.addEventListener("hms:hospital-changed", onChange);
    return () => window.removeEventListener("hms:hospital-changed", onChange);
  }, []);

  const openAttachments = async (row) => {
    setActive(row);
    setOpen(true);
    setAttachments([]);
    try {
      const { data } = await api.get(`/lab/results/${row.order_id}/attachments`);
      setAttachments(data);
    } catch {
      toast.error("Failed to load attachments");
    }
  };

  const onUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file || !active) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api.post(`/lab/results/${active.order_id}/upload`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      toast.success(`Uploaded ${file.name}`);
      const { data } = await api.get(`/lab/results/${active.order_id}/attachments`);
      setAttachments(data);
      load();
    } catch (err) {
      toast.error("Upload failed");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const openDownload = async (att) => {
    try {
      const { data } = await api.get(`/lab/attachments/${att.id}/sign`);
      const url = `${API}/lab/attachments/${att.id}/download?sig=${encodeURIComponent(data.sig)}&exp=${data.exp}&uid=${encodeURIComponent(data.uid)}`;
      window.open(url, "_blank", "noopener,noreferrer");
    } catch {
      toast.error("Failed to authorize download");
    }
  };

  const urgencyBadge = (u) =>
    u === "high"   ? "bg-rose-600 text-white border-rose-600 hover:bg-rose-700" :
    u === "medium" ? "bg-amber-100 text-amber-900 border-amber-200" :
                     "bg-emerald-100 text-emerald-800 border-emerald-200";

  const flagIcon = (flag) => {
    if (flag === "Brain Hemorrhage") return <Brain className="w-3.5 h-3.5" />;
    if (flag === "Consolidation")    return <Activity className="w-3.5 h-3.5" />;
    if (flag === "Mass Lesion")      return <AlertTriangle className="w-3.5 h-3.5" />;
    return null;
  };

  const high = rows.filter((r) => r.urgency === "high").length;
  const pending = rows.filter((r) => r.status === "Pending").length;
  const totalFiles = rows.reduce((a, r) => a + (r.attachment_count || 0), 0);

  return (
    <div className="space-y-6 fade-up" data-testid="lab-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("lab.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("lab.subtitle")}</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <Card className="p-5 bg-white" data-testid="lab-kpi-orders">
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("lab.total_orders")}</div>
          <div className="font-outfit text-3xl font-semibold text-slate-900 tabular mt-1">{rows.length}</div>
        </Card>
        <Card className="p-5 bg-white" data-testid="lab-kpi-pending">
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("lab.pending")}</div>
          <div className="font-outfit text-3xl font-semibold text-slate-900 tabular mt-1">{pending}</div>
        </Card>
        <Card className="p-5 bg-white">
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("lab.files_uploaded")}</div>
          <div className="font-outfit text-3xl font-semibold text-slate-900 tabular mt-1">{totalFiles}</div>
        </Card>
        <Card className="p-5 bg-rose-50 border-rose-200" data-testid="lab-kpi-high">
          <div className="text-xs uppercase tracking-widest text-rose-700 font-semibold">{t("lab.high_urgency")}</div>
          <div className="font-outfit text-3xl font-semibold text-rose-900 tabular mt-1">{high}</div>
          <div className="text-xs text-rose-700 mt-1">{t("lab.flagged")}</div>
        </Card>
      </div>

      <Card className="p-5 bg-white">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <FlaskConical className="w-4 h-4 text-teal-600" />
            <h3 className="font-outfit text-lg font-medium text-slate-900">{t("lab.pending_results")}</h3>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="lab-results-table">
            <thead>
              <tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                <th className="py-3 pr-4 font-semibold">{t("lab.col_order")}</th>
                <th className="py-3 pr-4 font-semibold">{t("lab.col_patient")}</th>
                <th className="py-3 pr-4 font-semibold">{t("lab.col_test")}</th>
                <th className="py-3 pr-4 font-semibold">{t("lab.col_triage")}</th>
                <th className="py-3 pr-4 font-semibold">{t("lab.col_urgency")}</th>
                <th className="py-3 pr-4 font-semibold">{t("lab.col_status")}</th>
                <th className="py-3 pr-4 font-semibold">{t("lab.col_files")}</th>
                <th className="py-3 pr-4 font-semibold">{t("lab.col_action")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-b border-slate-100 hover:bg-slate-50 transition-colors" data-testid={`lab-row-${r.order_id}`}>
                  <td className="py-3 pr-4 font-mono text-xs text-slate-700 tabular">{r.order_id}</td>
                  <td className="py-3 pr-4">
                    <div className="font-medium text-slate-900">{r.patient_name}</div>
                    <div className="font-mono text-[11px] text-slate-500">{r.patient_uhid}</div>
                  </td>
                  <td className="py-3 pr-4 text-slate-700">{r.test}</td>
                  <td className="py-3 pr-4">
                    <span className="inline-flex items-center gap-1.5 text-slate-700">
                      {flagIcon(r.ai_triage)}
                      <span className={r.ai_triage === "Normal" ? "text-emerald-700" : "text-rose-700 font-medium"}>{r.ai_triage}</span>
                    </span>
                  </td>
                  <td className="py-3 pr-4">
                    <Badge variant="outline" className={urgencyBadge(r.urgency)}>{r.urgency}</Badge>
                  </td>
                  <td className="py-3 pr-4 text-slate-600">{r.status}</td>
                  <td className="py-3 pr-4">
                    {r.attachment_count > 0 ? (
                      <Badge variant="outline" className="bg-teal-50 text-teal-700 border-teal-200">
                        <Paperclip className="w-3 h-3 mr-1" /> {r.attachment_count}
                      </Badge>
                    ) : <span className="text-xs text-slate-400">—</span>}
                  </td>
                  <td className="py-3 pr-4">
                    <div className="flex gap-1.5">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => openAttachments(r)}
                        data-testid={`attach-${r.order_id}`}
                      >
                        <Upload className="w-3.5 h-3.5 mr-1.5" /> {t("lab.btn_files")}
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => runVision(r.order_id)}
                        disabled={visionBusy[r.order_id]}
                        data-testid={`vision-${r.order_id}`}
                        title="Run Diagnostic Vision (AI radiology read)"
                        className={r.ai_diagnosis ? "bg-violet-50 border-violet-200 text-violet-700" : ""}
                      >
                        {visionBusy[r.order_id] ? <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 mr-1.5" />}
                        {r.ai_diagnosis ? t("lab.btn_revision") : t("lab.btn_vision")}
                      </Button>
                    </div>
                    {r.ai_diagnosis && (
                      <div className="mt-1.5 flex items-center gap-1.5 flex-wrap">
                        <span className="text-[10px] text-violet-700 font-medium" data-testid={`vision-result-${r.order_id}`}>
                          {r.ai_diagnosis.urgency?.toUpperCase()} · {r.ai_diagnosis.confidence_pct}% conf
                        </span>
                        {r.ai_diagnosis.acknowledged_by ? (
                          <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] py-0 h-4" data-testid={`ack-badge-${r.order_id}`}>
                            ✓ {r.ai_diagnosis.acknowledged_by}
                          </Badge>
                        ) : (
                          <Button size="sm" variant="ghost" className="h-5 text-[10px] px-1.5 text-violet-700 hover:bg-violet-50" onClick={() => openAcknowledge(r)} data-testid={`ack-btn-${r.order_id}`}>
                            {t("lab.acknowledge")}
                          </Button>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Attachments Dialog */}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>
              {active?.order_id} · {active?.test}
            </DialogTitle>
            <p className="text-sm text-slate-500">Patient: {active?.patient_name} · {active?.patient_uhid}</p>
          </DialogHeader>

          <div className="space-y-3">
            <div className="border-2 border-dashed border-slate-200 rounded-lg p-6 text-center hover:border-teal-400 transition-colors">
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.dcm,.png,.jpg,.jpeg"
                onChange={onUpload}
                className="hidden"
                data-testid="file-input"
              />
              <Upload className="w-8 h-8 text-slate-400 mx-auto mb-2" />
              <div className="text-sm text-slate-700 font-medium">{t("lab.upload_help")}</div>
              <div className="text-xs text-slate-500 mt-1">Max 50MB · PDF, DICOM, PNG, JPG</div>
              <Button
                onClick={() => fileRef.current?.click()}
                disabled={uploading}
                className="mt-3 bg-teal-700 hover:bg-teal-800 text-white"
                data-testid="upload-btn"
              >
                {uploading ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Upload className="w-4 h-4 mr-2" />}
                {t("lab.choose_file")}
              </Button>
            </div>

            <div>
              <div className="text-xs uppercase tracking-widest text-slate-600 font-semibold mb-2">
                {t("lab.col_files")} ({attachments.length})
              </div>
              {attachments.length === 0 ? (
                <div className="text-sm text-slate-400 py-4 text-center">{t("lab.no_files")}</div>
              ) : (
                <div className="space-y-2" data-testid="attachments-list">
                  {attachments.map((att) => {
                    const isDicom = att.original_filename.toLowerCase().endsWith(".dcm") ||
                                    att.content_type === "application/dicom";
                    return (
                      <div key={att.id} className="flex items-center gap-3 p-3 border border-slate-200 rounded-lg hover:bg-slate-50">
                        <FileText className={`w-4 h-4 flex-shrink-0 ${isDicom ? "text-violet-600" : "text-teal-600"}`} />
                        <div className="flex-1 min-w-0">
                          <div className="text-sm font-medium text-slate-900 truncate flex items-center gap-2">
                            {att.original_filename}
                            {isDicom && <Badge variant="outline" className="bg-violet-50 text-violet-800 border-violet-200 text-[10px]">DICOM</Badge>}
                          </div>
                          <div className="text-xs text-slate-500 tabular">
                            {(att.size / 1024).toFixed(1)} KB · uploaded by {att.uploaded_by}
                          </div>
                        </div>
                        {isDicom ? (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => setViewerAtt(att)}
                            data-testid={`view-dicom-${att.id}`}
                            className="border-violet-300 text-violet-700 hover:bg-violet-50"
                          >
                            <Eye className="w-3.5 h-3.5 mr-1.5" /> {t("lab.view_dicom")}
                          </Button>
                        ) : (
                          <Button size="sm" variant="outline" onClick={() => openDownload(att)} data-testid={`download-${att.id}`}>
                            <ExternalLink className="w-3.5 h-3.5 mr-1.5" /> {t("lab.view")}
                          </Button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* DICOM Viewer Dialog */}
      <Dialog open={!!viewerAtt} onOpenChange={(o) => { if (!o) setViewerAtt(null); }}>
        <DialogContent className="max-w-4xl">
          <DialogHeader>
            <DialogTitle>{t("lab.dicom_viewer")}</DialogTitle>
          </DialogHeader>
          {viewerAtt && (
            <DicomViewer attachmentId={viewerAtt.id} filename={viewerAtt.original_filename} />
          )}
        </DialogContent>
      </Dialog>

      {/* AI Diagnosis Acknowledge Dialog */}
      <Dialog open={ackOpen} onOpenChange={setAckOpen}>
        <DialogContent className="max-w-lg" data-testid="ack-dialog">
          <DialogHeader>
            <DialogTitle>{t("lab.signoff_title")} · {ackTarget?.order_id}</DialogTitle>
          </DialogHeader>
          {ackTarget?.ai_diagnosis && (
            <div className="space-y-4">
              <div className="p-3 rounded-lg bg-violet-50 border border-violet-200 text-sm">
                <div className="font-semibold text-violet-900 mb-1">{ackTarget.ai_diagnosis.top_finding}</div>
                <div className="text-xs text-violet-700">
                  {t("lab.col_urgency")}: {ackTarget.ai_diagnosis.urgency?.toUpperCase()} · Confidence: {ackTarget.ai_diagnosis.confidence_pct}% · Model: {ackTarget.ai_diagnosis.model}
                </div>
                <div className="text-xs text-slate-700 mt-2 italic">{ackTarget.ai_diagnosis.correlation}</div>
              </div>
              <div className="flex gap-2">
                <Button
                  variant={ackForm.agree ? "default" : "outline"}
                  className={ackForm.agree ? "bg-emerald-600 hover:bg-emerald-700" : ""}
                  onClick={() => setAckForm((f) => ({ ...f, agree: true }))}
                  data-testid="ack-agree-btn"
                >{t("lab.agree")}</Button>
                <Button
                  variant={!ackForm.agree ? "default" : "outline"}
                  className={!ackForm.agree ? "bg-rose-600 hover:bg-rose-700" : ""}
                  onClick={() => setAckForm((f) => ({ ...f, agree: false }))}
                  data-testid="ack-disagree-btn"
                >{t("lab.disagree")}</Button>
              </div>
              <div>
                <label className="text-xs font-semibold uppercase tracking-widest text-slate-600">{t("lab.radiologist_note")}</label>
                <textarea
                  className="w-full mt-1.5 p-2 border border-slate-200 rounded-md text-sm min-h-[80px]"
                  placeholder="Optional clinical correlation or additional findings…"
                  value={ackForm.note}
                  onChange={(e) => setAckForm((f) => ({ ...f, note: e.target.value }))}
                  data-testid="ack-note"
                />
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setAckOpen(false)}>{t("common.cancel")}</Button>
                <Button onClick={submitAcknowledge} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="ack-submit">
                  {t("lab.signoff_btn")}
                </Button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
