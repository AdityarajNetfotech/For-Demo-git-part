import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Heart, Sparkles, ShieldCheck, KeyRound, Loader2, CheckCircle2, AlertCircle, Link2 } from "lucide-react";
import { toast } from "sonner";

/**
 * Generate / Link an ABHA (Ayushman Bharat Health Account) number for a patient.
 *
 * Three tabs:
 *  - Quick  — single-call sandbox generation (mobile + DOB only)
 *  - Aadhaar — 3-step flow (send OTP → verify → create) that mirrors the real
 *    ABDM gateway production sequence; sandbox accepts OTP "123456".
 *  - Link   — attach an existing ABHA number issued elsewhere.
 *
 * `mode` is the hospital's `abdm_environment` (sandbox|production). In
 * production mode the Quick tab is disabled because the gateway requires
 * Aadhaar OTP verification.
 */
export default function AbhaGeneratorDialog({ open, onOpenChange, patient, mode = "sandbox", onSuccess }) {
  const [tab, setTab] = useState("aadhaar");
  const [busy, setBusy] = useState(false);

  // Quick form
  const [dob, setDob] = useState("");
  const [mobile, setMobile] = useState(patient?.phone || "");

  // Aadhaar OTP form
  const [aadhaar, setAadhaar] = useState("");
  const [otp, setOtp] = useState("");
  const [healthId, setHealthId] = useState("");
  const [txnId, setTxnId] = useState(null);
  const [otpVerified, setOtpVerified] = useState(false);
  const [sandboxOtpHint, setSandboxOtpHint] = useState(null);

  // Link form
  const [linkAbha, setLinkAbha] = useState("");
  const [linkAddress, setLinkAddress] = useState("");

  useEffect(() => {
    if (open) {
      setTab(mode === "production" ? "aadhaar" : "quick");
      setBusy(false);
      setTxnId(null); setOtpVerified(false); setOtp(""); setAadhaar(""); setHealthId("");
      setLinkAbha(""); setLinkAddress("");
      setDob(""); setMobile(patient?.phone || "");
      setSandboxOtpHint(null);
    }
  }, [open, mode, patient]);

  const quickGenerate = async () => {
    if (!dob || !mobile) return toast.error("DOB and mobile required");
    setBusy(true);
    try {
      const { data } = await api.post("/abdm/abha/generate", {
        patient_uhid: patient.uhid,
        name: patient.name,
        dob,
        gender: patient.gender,
        mobile,
      });
      toast.success(data.existing ? `Already linked: ${data.abha_number}` : `ABHA created: ${data.abha_number}`);
      onSuccess?.(data);
      onOpenChange(false);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Generation failed");
    } finally { setBusy(false); }
  };

  const sendOtp = async () => {
    if (!/^\d{12}$/.test(aadhaar)) return toast.error("Aadhaar must be exactly 12 digits");
    setBusy(true);
    try {
      const { data } = await api.post("/abdm/abha/aadhaar/send-otp", {
        patient_uhid: patient.uhid, aadhaar,
      });
      setTxnId(data.txn_id);
      setSandboxOtpHint(data.sandbox_otp || null);
      toast.success(data.sandbox_otp ? `OTP sent (sandbox: ${data.sandbox_otp})` : "OTP sent to Aadhaar-linked mobile");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to send OTP");
    } finally { setBusy(false); }
  };

  const verifyOtp = async () => {
    if (!txnId) return toast.error("Send OTP first");
    if (!/^\d{4,8}$/.test(otp)) return toast.error("Enter the OTP");
    setBusy(true);
    try {
      const { data } = await api.post("/abdm/abha/aadhaar/verify-otp", {
        patient_uhid: patient.uhid, txn_id: txnId, otp,
      });
      setTxnId(data.txn_id);
      setOtpVerified(true);
      toast.success("OTP verified");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Verify failed");
    } finally { setBusy(false); }
  };

  const createAbha = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/abdm/abha/aadhaar/create", {
        patient_uhid: patient.uhid, txn_id: txnId,
        health_id: healthId || null,
      });
      toast.success(`ABHA created: ${data.abha_number}`);
      onSuccess?.(data);
      onOpenChange(false);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Create failed");
    } finally { setBusy(false); }
  };

  const link = async () => {
    if (!/^\d{2}-\d{4}-\d{4}-\d{4}$/.test(linkAbha)) {
      return toast.error("ABHA must be in xx-xxxx-xxxx-xxxx format");
    }
    setBusy(true);
    try {
      const { data } = await api.post("/abdm/abha/link", {
        patient_uhid: patient.uhid, abha_number: linkAbha, abha_address: linkAddress || null,
      });
      toast.success(`Linked: ${data.abha_number}`);
      onSuccess?.(data);
      onOpenChange(false);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Link failed");
    } finally { setBusy(false); }
  };

  const stepBadge = (active, done, label) => (
    <div className="flex items-center gap-1.5 text-xs">
      <div className={`w-5 h-5 rounded-full grid place-items-center text-[10px] font-semibold
        ${done ? "bg-emerald-600 text-white" : active ? "bg-orange-600 text-white" : "bg-slate-200 text-slate-500"}`}>
        {done ? <CheckCircle2 className="w-3 h-3" /> : label[0]}
      </div>
      <span className={done ? "text-emerald-700" : active ? "text-slate-900 font-medium" : "text-slate-400"}>{label}</span>
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg" data-testid="abha-dialog">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-md bg-orange-100 grid place-items-center text-orange-700">
              <Heart className="w-4 h-4" />
            </div>
            Generate ABHA · {patient?.name}
          </DialogTitle>
          <DialogDescription className="text-xs text-slate-500">
            Issue a 14-digit ABHA number via the ABDM gateway — required for nationwide consent-based record exchange.
          </DialogDescription>
        </DialogHeader>

        <div className="flex items-center justify-between mt-2">
          <Badge variant="outline" className="bg-orange-50 text-orange-800 border-orange-200" data-testid="abha-mode-badge">
            {mode === "production" ? "Production · live ABDM" : "Sandbox · simulated"}
          </Badge>
          {patient?.abha_number && (
            <Badge variant="outline" className="bg-emerald-50 text-emerald-800 border-emerald-200 font-mono text-xs"
                   data-testid="abha-existing-badge">
              Existing: {patient.abha_number}
            </Badge>
          )}
        </div>

        <Tabs value={tab} onValueChange={setTab} className="mt-2">
          <TabsList className="bg-slate-100">
            <TabsTrigger value="quick" disabled={mode === "production"} data-testid="abha-tab-quick">
              <Sparkles className="w-3.5 h-3.5 mr-1.5" />Quick
            </TabsTrigger>
            <TabsTrigger value="aadhaar" data-testid="abha-tab-aadhaar">
              <KeyRound className="w-3.5 h-3.5 mr-1.5" />Aadhaar OTP
            </TabsTrigger>
            <TabsTrigger value="link" data-testid="abha-tab-link">
              <Link2 className="w-3.5 h-3.5 mr-1.5" />Link existing
            </TabsTrigger>
          </TabsList>

          <TabsContent value="quick" className="mt-3 space-y-3" data-testid="abha-quick-tab">
            <Card className="p-3 bg-slate-50 border-slate-200 text-xs text-slate-600 flex items-start gap-2">
              <Sparkles className="w-3.5 h-3.5 text-orange-600 mt-0.5" />
              <div>Single-call sandbox issuance — deterministic ABHA for demos. <strong>Not available in production</strong> (use Aadhaar OTP).</div>
            </Card>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label>Date of Birth</Label>
                <Input type="date" value={dob} onChange={(e) => setDob(e.target.value)} className="mt-1" data-testid="abha-quick-dob" />
              </div>
              <div>
                <Label>Mobile</Label>
                <Input value={mobile} onChange={(e) => setMobile(e.target.value)} className="mt-1 font-mono" data-testid="abha-quick-mobile" />
              </div>
            </div>
            <DialogFooter>
              <Button onClick={quickGenerate} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="abha-quick-submit">
                {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Heart className="w-4 h-4 mr-2" />}
                Generate ABHA
              </Button>
            </DialogFooter>
          </TabsContent>

          <TabsContent value="aadhaar" className="mt-3 space-y-3" data-testid="abha-aadhaar-tab">
            <div className="flex items-center gap-3 px-1">
              {stepBadge(!txnId, !!txnId, "1. Send OTP")}
              <div className="flex-1 h-px bg-slate-200" />
              {stepBadge(!!txnId && !otpVerified, otpVerified, "2. Verify")}
              <div className="flex-1 h-px bg-slate-200" />
              {stepBadge(otpVerified, false, "3. Create")}
            </div>

            {!txnId && (
              <div data-testid="abha-step-send">
                <Label>Aadhaar number <span className="text-xs text-slate-400 font-normal">(12 digits · never stored)</span></Label>
                <Input
                  value={aadhaar}
                  onChange={(e) => setAadhaar(e.target.value.replace(/\D/g, "").slice(0, 12))}
                  className="mt-1 font-mono"
                  placeholder="xxxxxxxxxxxx"
                  data-testid="abha-aadhaar-input"
                />
                <div className="mt-2 text-[11px] text-slate-500 flex items-start gap-1.5">
                  <ShieldCheck className="w-3 h-3 mt-0.5 flex-shrink-0" />
                  Audit log records only the last 4 digits. Full Aadhaar is sent to ABDM and dropped server-side.
                </div>
                <DialogFooter className="mt-3">
                  <Button onClick={sendOtp} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="abha-send-otp-btn">
                    {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : null}Send OTP
                  </Button>
                </DialogFooter>
              </div>
            )}

            {txnId && !otpVerified && (
              <div data-testid="abha-step-verify">
                <Label>OTP</Label>
                <Input
                  value={otp}
                  onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 8))}
                  className="mt-1 font-mono tracking-widest text-lg"
                  placeholder="••••••"
                  data-testid="abha-otp-input"
                />
                {sandboxOtpHint && (
                  <div className="mt-2 text-[11px] text-amber-700 flex items-center gap-1.5 bg-amber-50 p-2 rounded border border-amber-200">
                    <AlertCircle className="w-3 h-3" />Sandbox hint: OTP is <code className="font-mono ml-1">{sandboxOtpHint}</code>
                  </div>
                )}
                <DialogFooter className="mt-3">
                  <Button variant="outline" onClick={() => setTxnId(null)} data-testid="abha-reset-btn">Restart</Button>
                  <Button onClick={verifyOtp} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="abha-verify-otp-btn">
                    {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : null}Verify
                  </Button>
                </DialogFooter>
              </div>
            )}

            {otpVerified && (
              <div data-testid="abha-step-create">
                <Label>ABHA Address <span className="text-xs text-slate-400 font-normal">(optional)</span></Label>
                <div className="mt-1 flex items-center gap-2">
                  <Input
                    value={healthId}
                    onChange={(e) => setHealthId(e.target.value.replace(/[^a-z0-9.]/gi, "").toLowerCase())}
                    placeholder="rita.sharma"
                    className="font-mono"
                    data-testid="abha-healthid-input"
                  />
                  <span className="text-sm text-slate-500 font-mono">@abdm</span>
                </div>
                <div className="mt-3 text-[11px] text-emerald-700 flex items-center gap-1.5">
                  <CheckCircle2 className="w-3 h-3" />OTP verified — ready to issue ABHA
                </div>
                <DialogFooter className="mt-3">
                  <Button onClick={createAbha} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="abha-create-btn">
                    {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Heart className="w-4 h-4 mr-2" />}Create ABHA
                  </Button>
                </DialogFooter>
              </div>
            )}
          </TabsContent>

          <TabsContent value="link" className="mt-3 space-y-3" data-testid="abha-link-tab">
            <Card className="p-3 bg-slate-50 border-slate-200 text-xs text-slate-600 flex items-start gap-2">
              <Link2 className="w-3.5 h-3.5 text-orange-600 mt-0.5" />
              <div>Patient already has an ABHA issued elsewhere? Link it here to enable consent-based record exchange.</div>
            </Card>
            <div>
              <Label>ABHA Number</Label>
              <Input
                value={linkAbha}
                onChange={(e) => setLinkAbha(e.target.value)}
                placeholder="91-1234-5678-9012"
                className="mt-1 font-mono"
                data-testid="abha-link-input"
              />
            </div>
            <div>
              <Label>ABHA Address <span className="text-xs text-slate-400 font-normal">(optional)</span></Label>
              <Input
                value={linkAddress}
                onChange={(e) => setLinkAddress(e.target.value)}
                placeholder="rita@abdm"
                className="mt-1 font-mono"
                data-testid="abha-link-address"
              />
            </div>
            <DialogFooter>
              <Button onClick={link} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="abha-link-btn">
                {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Link2 className="w-4 h-4 mr-2" />}Link ABHA
              </Button>
            </DialogFooter>
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
