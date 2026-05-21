import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, API } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { useAuth } from "@/auth/AuthContext";
import { Calendar, Pill, FileText, Shield, ToggleRight, ExternalLink, Paperclip, Heart, Link2, ShieldOff } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toast } from "sonner";
import { useTranslation } from "react-i18next";

export default function PatientPortal() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const nav = useNavigate();
  const [data, setData] = useState(null);
  const [appts, setAppts] = useState([]);
  const [consents, setConsents] = useState([]);
  const [reports, setReports] = useState([]);
  const [pid, setPid] = useState(null);
  const [reportAtts, setReportAtts] = useState({});
  const [abha, setAbha] = useState(null);         // { abha_number, abha_address, consents }
  const [linkOpen, setLinkOpen] = useState(false);
  const [linkNum, setLinkNum] = useState("");
  const [linkAddr, setLinkAddr] = useState("");
  const [linkBusy, setLinkBusy] = useState(false);
  // Share my records dialog
  const [shareOpen, setShareOpen] = useState(false);
  const [shareHfr, setShareHfr] = useState("");
  const [shareTypes, setShareTypes] = useState({ Prescription: true, DiagnosticReport: true });
  const [shareBusy, setShareBusy] = useState(false);

  // Hard role-guard: only patient role uses /portal. Other roles bounce to dashboard.
  useEffect(() => {
    if (user && user.role !== "patient") {
      toast.error("Patient portal is only available to patient accounts");
      nav("/dashboard", { replace: true });
    }
  }, [user, nav]);

  const loadReportAttachments = async (order_id) => {
    if (reportAtts[order_id]) return;
    try {
      const { data } = await api.get(`/me/lab-reports/${order_id}/attachments`);
      setReportAtts((m) => ({ ...m, [order_id]: data }));
    } catch {
      toast.error("Failed to load attachments");
    }
  };

  useEffect(() => {
    if (!user || user.role !== "patient") return;  // guard above will redirect
    api.get("/me/patient").then((r) => {
      const me = r.data.patient;
      if (!me) {
        toast.error("No patient record linked to your account");
        return;
      }
      setPid(me.id);
      Promise.all([
        api.get(`/patients/${me.id}/timeline`),
        api.get("/appointments"),
        api.get(`/consent/${me.id}`),
        api.get("/me/lab-reports"),
        api.get("/abdm/me/abha").catch(() => ({ data: null })),
      ]).then(([t, a, c, lr, ab]) => {
        setData(t.data);
        setAppts(a.data);
        setConsents(c.data);
        setReports(lr.data);
        setAbha(ab.data);
      });
    });
  }, [user]);

  const refreshAbha = () => api.get("/abdm/me/abha").then((r) => setAbha(r.data)).catch(() => {});

  const linkMyAbha = async () => {
    if (!/^\d{2}-\d{4}-\d{4}-\d{4}$/.test(linkNum)) {
      return toast.error("ABHA must be in xx-xxxx-xxxx-xxxx format");
    }
    setLinkBusy(true);
    try {
      await api.post("/abdm/me/abha/link", { abha_number: linkNum, abha_address: linkAddr || null });
      toast.success("ABHA linked");
      setLinkOpen(false); setLinkNum(""); setLinkAddr("");
      refreshAbha();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Link failed");
    } finally { setLinkBusy(false); }
  };

  const shareMyRecords = async () => {
    const types = Object.entries(shareTypes).filter(([, v]) => v).map(([k]) => k);
    if (types.length === 0) return toast.error("Select at least one record type");
    setShareBusy(true);
    try {
      const { data: c } = await api.post("/abdm/me/records/share", {
        target_hfr: shareHfr || null,
        purpose: "PATRQT",
        record_types: types,
        expires_in_days: 30,
      });
      toast.success(`Share request created · ${c.id}`);
      setShareOpen(false); setShareHfr("");
      refreshAbha();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Share failed");
    } finally { setShareBusy(false); }
  };

  const toggleConsent = async (c) => {
    try {
      await api.post(`/consent/${pid}/toggle`, { consent_id: c.id, granted: !c.granted });
      const r = await api.get(`/consent/${pid}`); setConsents(r.data);
      toast.success(`Consent ${!c.granted ? "granted" : "revoked"}`);
    } catch { toast.error("Failed"); }
  };

  const downloadAtt = async (att) => {
    try {
      const { data } = await api.get(`/lab/attachments/${att.id}/sign`);
      return `${API}/lab/attachments/${att.id}/download?sig=${encodeURIComponent(data.sig)}&exp=${data.exp}&uid=${encodeURIComponent(data.uid)}`;
    } catch {
      toast.error("Failed to authorize download");
      return null;
    }
  };

  const openAtt = async (att) => {
    const url = await downloadAtt(att);
    if (url) window.open(url, "_blank", "noopener,noreferrer");
  };

  if (!data) return <div className="text-slate-500">{t("portal.loading_health")}</div>;
  const { patient: p, prescriptions, claims } = data;
  const upcoming = appts.filter(a => a.start_time > new Date().toISOString());

  return (
    <div className="space-y-6 fade-up" data-testid="patient-portal-page">
      <div className="bg-gradient-to-r from-teal-600 to-sky-600 rounded-xl p-6 text-white">
        <div className="text-sm text-teal-100">{t("portal.welcome_back")}</div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight mt-1">{p.name}</h1>
        <div className="text-xs text-teal-100 font-mono mt-1">{p.uhid} · {t("portal.login")}: {user.username}</div>
        <div className="flex gap-6 mt-5 text-sm">
          <div><div className="text-teal-100 text-xs uppercase tracking-widest font-semibold">{t("portal.active_rx")}</div><div className="font-outfit text-2xl font-semibold tabular mt-0.5">{prescriptions.length}</div></div>
          <div><div className="text-teal-100 text-xs uppercase tracking-widest font-semibold">{t("portal.upcoming_visits")}</div><div className="font-outfit text-2xl font-semibold tabular mt-0.5">{upcoming.length}</div></div>
          <div><div className="text-teal-100 text-xs uppercase tracking-widest font-semibold">{t("portal.reports")}</div><div className="font-outfit text-2xl font-semibold tabular mt-0.5">{reports.length}</div></div>
          <div><div className="text-teal-100 text-xs uppercase tracking-widest font-semibold">{t("portal.insurance")}</div><div className="font-outfit text-lg font-medium mt-0.5">{p.insurance_provider}</div></div>
        </div>
      </div>

      {/* ABDM · ABHA Card */}
      {abha && (
        <Card className="p-5 bg-white border-orange-200 border" data-testid="portal-abha-card">
          <div className="flex items-start justify-between flex-wrap gap-3">
            <div className="flex items-start gap-3">
              <div className="w-10 h-10 rounded-lg bg-orange-100 grid place-items-center text-orange-700">
                <Heart className="w-5 h-5" />
              </div>
              <div>
                <div className="text-xs uppercase tracking-widest text-orange-700 font-semibold">ABDM · ABHA</div>
                {abha.abha_number ? (
                  <>
                    <div className="font-mono text-sm font-semibold text-slate-900 mt-1" data-testid="portal-abha-number">
                      {abha.abha_number}
                    </div>
                    {abha.abha_address && (
                      <div className="text-xs text-slate-500 font-mono" data-testid="portal-abha-address">
                        {abha.abha_address}
                      </div>
                    )}
                  </>
                ) : (
                  <div className="text-sm text-slate-600 mt-1 max-w-md">
                    Link your existing ABHA to enable secure record exchange across all ABDM-participating hospitals in India.
                  </div>
                )}
              </div>
            </div>
            <div className="flex gap-2">
              {abha.abha_number ? (
                <>
                  <Button size="sm" variant="outline" onClick={() => setShareOpen(true)} data-testid="portal-share-btn">
                    <Heart className="w-3.5 h-3.5 mr-1.5" />Share my records
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => setLinkOpen(true)} data-testid="portal-abha-relink-btn">
                    <Link2 className="w-3.5 h-3.5 mr-1.5" />Update ABHA
                  </Button>
                </>
              ) : (
                <Button size="sm" className="bg-orange-600 hover:bg-orange-700 text-white"
                        onClick={() => setLinkOpen(true)} data-testid="portal-abha-link-btn">
                  <Link2 className="w-3.5 h-3.5 mr-1.5" />Link my ABHA
                </Button>
              )}
            </div>
          </div>

          {/* Consents touching this patient */}
          {abha.consents?.length > 0 && (
            <div className="mt-4 pt-4 border-t border-slate-100">
              <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-2">
                Consents on your records ({abha.consents.length})
              </div>
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {abha.consents.slice(0, 10).map((c) => (
                  <div key={c.id} className="flex items-center justify-between text-xs border border-slate-200 rounded-md p-2"
                       data-testid={`portal-consent-${c.id}`}>
                    <div>
                      <span className="font-mono text-slate-500">{c.id}</span>
                      <span className="ml-2 text-slate-700">
                        {c.direction === "inbound" ? "Pulled into" : "Shared from"} this hospital ·{" "}
                        {c.requested_record_types?.join(", ")}
                      </span>
                    </div>
                    <Badge
                      variant="outline"
                      className={
                        c.status === "GRANTED" ? "bg-emerald-50 text-emerald-700 border-emerald-200" :
                        c.status === "REVOKED" ? "bg-rose-50 text-rose-700 border-rose-200" :
                        "bg-amber-50 text-amber-800 border-amber-200"
                      }
                    >
                      {c.status === "REVOKED" && <ShieldOff className="w-2.5 h-2.5 mr-1" />}
                      {c.status}
                    </Badge>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>
      )}

      <Tabs defaultValue="appointments">
        <TabsList className="bg-slate-100">
          <TabsTrigger value="appointments" data-testid="tab-appointments"><Calendar className="w-3.5 h-3.5 mr-1.5" />{t("portal.tab_appointments")}</TabsTrigger>
          <TabsTrigger value="medications" data-testid="tab-meds"><Pill className="w-3.5 h-3.5 mr-1.5" />{t("portal.tab_meds")}</TabsTrigger>
          <TabsTrigger value="reports" data-testid="tab-reports"><FileText className="w-3.5 h-3.5 mr-1.5" />{t("portal.tab_reports")}</TabsTrigger>
          <TabsTrigger value="insurance" data-testid="tab-insurance"><Shield className="w-3.5 h-3.5 mr-1.5" />{t("portal.tab_insurance")}</TabsTrigger>
          <TabsTrigger value="consent" data-testid="tab-consent"><ToggleRight className="w-3.5 h-3.5 mr-1.5" />{t("portal.tab_consent")}</TabsTrigger>
        </TabsList>

        <TabsContent value="appointments" className="mt-4">
          <Card className="p-5">
            {appts.length === 0 ? <div className="text-sm text-slate-500 py-4 text-center">{t("portal.no_appointments")}</div> : (
              <div className="space-y-2">
                {appts.slice(0,8).map((a) => (
                  <div key={a.id} className="flex items-center justify-between p-3 border border-slate-200 rounded-lg" data-testid={`appt-row-${a.id}`}>
                    <div><div className="font-medium text-slate-900">{a.department} · {a.doctor_username}</div><div className="text-xs text-slate-500 tabular">{a.start_time.slice(0,16).replace("T"," ")}</div></div>
                    <Badge variant="outline" className="bg-sky-50 text-sky-700 border-sky-200">{a.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </TabsContent>

        <TabsContent value="medications" className="mt-4">
          <Card className="p-5">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                <th className="py-3 pr-4 font-semibold">{t("portal.col_drug")}</th><th className="py-3 pr-4 font-semibold">{t("portal.col_dose")}</th><th className="py-3 pr-4 font-semibold">{t("portal.col_frequency")}</th><th className="py-3 pr-4 font-semibold">{t("portal.col_prescribed")}</th>
              </tr></thead>
              <tbody>{prescriptions.map((rx)=>(
                <tr key={rx.id} className="border-b border-slate-100"><td className="py-3 pr-4 font-medium">{rx.drug}</td><td className="py-3 pr-4">{rx.dose}</td><td className="py-3 pr-4 font-mono text-xs">{rx.frequency}</td><td className="py-3 pr-4 text-slate-500 tabular">{rx.date}</td></tr>
              ))}</tbody>
            </table>
          </Card>
        </TabsContent>

        <TabsContent value="reports" className="mt-4">
          <Card className="p-5" data-testid="reports-tab">
            {reports.length === 0 ? (
              <div className="text-sm text-slate-500 py-6 text-center">{t("portal.no_reports")}</div>
            ) : (
              <div className="space-y-3">
                {reports.map((r) => (
                  <div key={r.id} className="border border-slate-200 rounded-lg p-4" data-testid={`report-${r.order_id}`}>
                    <div className="flex items-center justify-between flex-wrap gap-2">
                      <div>
                        <div className="font-medium text-slate-900">{r.test}</div>
                        <div className="text-xs text-slate-500 tabular">{t("portal.order")}: <span className="font-mono">{r.order_id}</span> · {t("portal.ordered")} {r.ordered_at.slice(0,10)}</div>
                      </div>
                      <Badge variant="outline" className={r.status === "Dispatched" ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-sky-50 text-sky-700 border-sky-200"}>{r.status}</Badge>
                    </div>
                    {r.impression && (
                      <div className="mt-3 p-3 bg-slate-50 rounded text-sm">
                        <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-1">{t("portal.impression")}</div>
                        <div className="text-slate-700">{r.impression}</div>
                      </div>
                    )}
                    {r.attachment_count > 0 && (
                      <div className="mt-3">
                        {!reportAtts[r.order_id] ? (
                          <Button size="sm" variant="outline" onClick={() => loadReportAttachments(r.order_id)} data-testid={`load-atts-${r.order_id}`}>
                            <Paperclip className="w-3 h-3 mr-1.5" />{t(r.attachment_count > 1 ? "portal.show_attachments_other" : "portal.show_attachments_one", { count: r.attachment_count })}
                          </Button>
                        ) : (
                          <div className="flex flex-wrap gap-2">
                            {reportAtts[r.order_id].map((att) => (
                              <Button key={att.id} size="sm" variant="outline" onClick={() => openAtt(att)} data-testid={`report-file-${att.id}`}>
                                <Paperclip className="w-3 h-3 mr-1.5" />{att.original_filename}
                                <ExternalLink className="w-3 h-3 ml-1.5" />
                              </Button>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </TabsContent>

        <TabsContent value="insurance" className="mt-4">
          <Card className="p-5 space-y-3 text-sm">
            <div className="grid grid-cols-2 gap-4"><div><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("portal.provider")}</div><div className="font-outfit text-lg font-semibold mt-0.5">{p.insurance_provider}</div></div><div><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("portal.cashless")}</div><Badge className="bg-emerald-100 text-emerald-800 border-emerald-200 hover:bg-emerald-100" variant="outline">{t("portal.cashless_active")}</Badge></div></div>
            {claims.length > 0 && <>
              <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mt-4 pt-4 border-t border-slate-200">{t("portal.recent_claims")}</div>
              {claims.map((c)=>(
                <div key={c.id} className="flex items-center justify-between"><span className="font-mono text-xs">{c.id} · {c.tpa}</span><span className="tabular font-medium">${c.amount.toLocaleString()}</span><Badge variant="outline" className="bg-slate-100 text-slate-700 border-slate-200">{c.status}</Badge></div>
              ))}
            </>}
          </Card>
        </TabsContent>

        <TabsContent value="consent" className="mt-4">
          <Card className="p-5">
            <div className="text-sm text-slate-700 mb-4">{t("portal.consent_intro")}</div>
            <div className="space-y-2">
              {consents.map((c)=>(
                <div key={c.id} className="flex items-center justify-between p-3 border border-slate-200 rounded-lg" data-testid={`consent-${c.id}`}>
                  <div><div className="font-medium text-slate-900">{c.scope}</div><div className="text-xs text-slate-500">{t("portal.granted_to")}: {c.granted_to}</div></div>
                  <Switch checked={c.granted} onCheckedChange={()=>toggleConsent(c)} className="data-[state=checked]:bg-teal-600" />
                </div>
              ))}
            </div>
          </Card>
        </TabsContent>
      </Tabs>

      {/* Patient ABHA link dialog */}
      <Dialog open={linkOpen} onOpenChange={setLinkOpen}>
        <DialogContent className="max-w-md" data-testid="portal-link-dialog">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Heart className="w-4 h-4 text-orange-600" />
              {abha?.abha_number ? "Update your ABHA" : "Link your ABHA"}
            </DialogTitle>
            <DialogDescription className="text-xs text-slate-500">
              Enter your existing ABHA number (issued by NHA or via the ABDM portal) to enable nationwide consent-based record exchange.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 mt-2">
            <div>
              <Label>ABHA Number</Label>
              <Input
                value={linkNum}
                onChange={(e) => setLinkNum(e.target.value)}
                placeholder="91-1234-5678-9012"
                className="mt-1 font-mono"
                data-testid="portal-link-abha-input"
              />
            </div>
            <div>
              <Label>ABHA Address <span className="text-xs text-slate-400 font-normal">(optional)</span></Label>
              <Input
                value={linkAddr}
                onChange={(e) => setLinkAddr(e.target.value)}
                placeholder="yourname@abdm"
                className="mt-1 font-mono"
                data-testid="portal-link-abha-address"
              />
            </div>
          </div>
          <DialogFooter className="mt-3">
            <Button onClick={linkMyAbha} disabled={linkBusy} className="bg-orange-600 hover:bg-orange-700 text-white"
                    data-testid="portal-link-submit-btn">
              {linkBusy ? "Linking…" : abha?.abha_number ? "Update" : "Link"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {/* Patient self-share dialog */}
      <Dialog open={shareOpen} onOpenChange={setShareOpen}>
        <DialogContent className="max-w-md" data-testid="portal-share-dialog">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Heart className="w-4 h-4 text-orange-600" />Share my records
            </DialogTitle>
            <DialogDescription className="text-xs text-slate-500">
              Issue a consent so another ABDM-participating hospital can pull your prior records. You can revoke this anytime from your portal.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 mt-2">
            <div>
              <Label>Destination hospital HFR <span className="text-xs text-slate-400 font-normal">(optional)</span></Label>
              <Input
                value={shareHfr}
                onChange={(e) => setShareHfr(e.target.value.toUpperCase())}
                placeholder="IN5500110011"
                className="mt-1 font-mono"
                data-testid="portal-share-hfr-input"
              />
              <p className="text-[11px] text-slate-500 mt-1">Leave blank to allow any ABDM-onboarded facility under PATRQT purpose.</p>
            </div>
            <div>
              <Label>Record types</Label>
              <div className="mt-2 space-y-1.5">
                {Object.keys(shareTypes).map((t) => (
                  <label key={t} className="flex items-center gap-2 text-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={shareTypes[t]}
                      onChange={() => setShareTypes((s) => ({ ...s, [t]: !s[t] }))}
                      className="accent-orange-600"
                      data-testid={`portal-share-type-${t.toLowerCase()}`}
                    />
                    {t}
                  </label>
                ))}
              </div>
            </div>
          </div>
          <DialogFooter className="mt-3">
            <Button onClick={shareMyRecords} disabled={shareBusy} className="bg-orange-600 hover:bg-orange-700 text-white"
                    data-testid="portal-share-submit-btn">
              {shareBusy ? "Creating…" : "Create share request"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
