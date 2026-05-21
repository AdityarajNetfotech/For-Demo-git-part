import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  Heart, ShieldCheck, AlertCircle, Loader2, ExternalLink, Save, Building2, CheckCircle2,
} from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/auth/AuthContext";

const EMPTY = {
  abdm_enabled: false,
  hfr_id: "",
  hpr_id: "",
  abdm_environment: "sandbox",
  abdm_client_id: "",
  abdm_client_secret: "",
};

export default function ABDMSettings() {
  const { user } = useAuth();
  const isSuper = user?.role === "super_admin";

  const [hospitals, setHospitals] = useState([]);
  const [hospitalId, setHospitalId] = useState(user?.hospital_id || "");
  const [form, setForm] = useState(EMPTY);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [existingClientIdSet, setExistingClientIdSet] = useState(false);

  // Load list of hospitals (super admin) or just current hospital (hospital admin)
  useEffect(() => {
    (async () => {
      try {
        if (isSuper) {
          const { data } = await api.get("/hospitals");
          setHospitals(data || []);
          if (!hospitalId && data?.length) setHospitalId(data[0].id);
        } else if (user?.hospital_id) {
          setHospitalId(user.hospital_id);
        }
      } catch (e) {
        toast.error("Failed to load hospitals");
      }
    })();
    // eslint-disable-next-line
  }, [isSuper]);

  // Load ABDM config for selected hospital
  useEffect(() => {
    if (!hospitalId) { setLoading(false); return; }
    setLoading(true);
    api.get(`/hospitals/${hospitalId}/abdm`)
      .then(({ data }) => {
        setForm({
          abdm_enabled: !!data.abdm_enabled,
          hfr_id: data.hfr_id || "",
          hpr_id: data.hpr_id || "",
          abdm_environment: data.abdm_environment || "sandbox",
          abdm_client_id: "",
          abdm_client_secret: "",
        });
        setExistingClientIdSet(!!data.client_id_set);
      })
      .catch((e) => toast.error(e?.response?.data?.detail || "Failed to load ABDM config"))
      .finally(() => setLoading(false));
  }, [hospitalId]);

  const currentHospital = useMemo(
    () => hospitals.find((h) => h.id === hospitalId) || null,
    [hospitals, hospitalId],
  );

  const save = async () => {
    if (form.abdm_enabled) {
      if (form.hfr_id && !/^IN\d{10}$/.test(form.hfr_id)) {
        return toast.error("HFR ID must be 'IN' followed by 10 digits (e.g. IN0123456789)");
      }
      if (form.abdm_environment === "production" && !existingClientIdSet) {
        if (!form.abdm_client_id || !form.abdm_client_secret) {
          return toast.error("Production ABDM requires client ID and secret");
        }
      }
    }
    setSaving(true);
    try {
      const payload = { ...form };
      if (!payload.abdm_client_id) delete payload.abdm_client_id;
      if (!payload.abdm_client_secret) delete payload.abdm_client_secret;
      if (!payload.hfr_id) delete payload.hfr_id;
      if (!payload.hpr_id) delete payload.hpr_id;
      await api.put(`/hospitals/${hospitalId}/abdm`, payload);
      toast.success(form.abdm_enabled ? "ABDM enabled · settings saved" : "ABDM disabled");
      if (payload.abdm_client_id) setExistingClientIdSet(true);
      setForm((f) => ({ ...f, abdm_client_id: "", abdm_client_secret: "" }));
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Save failed");
    } finally { setSaving(false); }
  };

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-slate-500" data-testid="abdm-settings-loading">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading ABDM settings…
      </div>
    );
  }

  return (
    <div className="space-y-6 fade-up max-w-3xl mx-auto" data-testid="abdm-settings-page">
      <div className="flex items-end justify-between flex-wrap gap-3">
        <div className="flex items-start gap-3">
          <div className="w-11 h-11 rounded-lg bg-orange-100 grid place-items-center text-orange-700">
            <Heart className="w-5 h-5" />
          </div>
          <div>
            <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">ABDM Integration</h1>
            <p className="text-sm text-slate-500 mt-1">
              Ayushman Bharat Digital Mission · India ·{" "}
              <a href="https://sandbox.abdm.gov.in/console/" target="_blank" rel="noreferrer"
                 className="text-teal-700 hover:underline inline-flex items-center gap-1" data-testid="abdm-console-link">
                NHA console <ExternalLink className="w-3 h-3" />
              </a>
            </p>
          </div>
        </div>
        <Badge
          variant="outline"
          className={form.abdm_enabled
            ? "bg-orange-50 text-orange-800 border-orange-200"
            : "bg-slate-50 text-slate-600 border-slate-200"}
          data-testid="abdm-status-badge"
        >
          {form.abdm_enabled ? `Active · ${form.abdm_environment}` : "Disabled"}
        </Badge>
      </div>

      {isSuper && (
        <Card className="p-4 bg-white" data-testid="abdm-hospital-picker">
          <Label className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Hospital</Label>
          <Select value={hospitalId} onValueChange={setHospitalId}>
            <SelectTrigger className="mt-2" data-testid="abdm-hospital-select">
              <SelectValue placeholder="Select a hospital" />
            </SelectTrigger>
            <SelectContent>
              {hospitals.map((h) => (
                <SelectItem key={h.id} value={h.id}>{h.name} · {h.city}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          {currentHospital && (
            <div className="mt-3 text-xs text-slate-500 flex items-center gap-2">
              <Building2 className="w-3.5 h-3.5" />
              <span className="font-mono">{currentHospital.code}</span> · {currentHospital.plan || "Professional"}
            </div>
          )}
        </Card>
      )}

      <Card className="p-6 bg-white" data-testid="abdm-config-card">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="font-outfit font-semibold text-slate-900">Enable ABDM</div>
            <div className="text-xs text-slate-500 mt-0.5">
              Patients in this hospital can have ABHA numbers, and care records can be exchanged via consent.
            </div>
          </div>
          <Switch
            checked={form.abdm_enabled}
            onCheckedChange={(v) => setForm({ ...form, abdm_enabled: v })}
            className="data-[state=checked]:bg-orange-600"
            data-testid="abdm-enable-toggle"
          />
        </div>

        {form.abdm_enabled && (
          <div className="mt-6 space-y-4" data-testid="abdm-config-fields">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <Label>HFR ID <span className="text-xs text-slate-400 font-normal">(Health Facility Registry)</span></Label>
                <Input
                  value={form.hfr_id}
                  onChange={(e) => setForm({ ...form, hfr_id: e.target.value.toUpperCase() })}
                  placeholder="IN0123456789"
                  className="font-mono mt-1"
                  data-testid="abdm-hfr-input"
                />
              </div>
              <div>
                <Label>HPR ID <span className="text-xs text-slate-400 font-normal">(Health Professional Registry)</span></Label>
                <Input
                  value={form.hpr_id}
                  onChange={(e) => setForm({ ...form, hpr_id: e.target.value })}
                  placeholder="dr.name@hpr"
                  className="font-mono mt-1"
                  data-testid="abdm-hpr-input"
                />
              </div>
            </div>

            <div>
              <Label>Environment</Label>
              <Select value={form.abdm_environment} onValueChange={(v) => setForm({ ...form, abdm_environment: v })}>
                <SelectTrigger className="mt-1" data-testid="abdm-env-select"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="sandbox">Sandbox · simulated ABHA</SelectItem>
                  <SelectItem value="production">Production · live ABDM gateway</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {form.abdm_environment === "production" && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 bg-amber-50 p-4 rounded-lg border border-amber-200"
                   data-testid="abdm-prod-creds">
                <div>
                  <Label>Client ID</Label>
                  <Input
                    value={form.abdm_client_id}
                    onChange={(e) => setForm({ ...form, abdm_client_id: e.target.value })}
                    placeholder={existingClientIdSet ? "•••• (saved · enter new to replace)" : "abdm-client-id"}
                    className="font-mono mt-1"
                    data-testid="abdm-client-id-input"
                  />
                </div>
                <div>
                  <Label>Client Secret</Label>
                  <Input
                    type="password"
                    value={form.abdm_client_secret}
                    onChange={(e) => setForm({ ...form, abdm_client_secret: e.target.value })}
                    placeholder={existingClientIdSet ? "•••• (saved · enter new to replace)" : ""}
                    className="font-mono mt-1"
                    data-testid="abdm-client-secret-input"
                  />
                </div>
                <div className="md:col-span-2 text-[11px] text-amber-900 flex items-start gap-1.5">
                  <AlertCircle className="w-3 h-3 mt-0.5 flex-shrink-0" />
                  Onboard your facility at <code className="font-mono mx-1">sandbox.abdm.gov.in/console</code> to obtain production credentials.
                  {existingClientIdSet && (
                    <Badge variant="outline" className="ml-2 bg-emerald-50 text-emerald-700 border-emerald-200">
                      <CheckCircle2 className="w-2.5 h-2.5 mr-1" />Credentials on file
                    </Badge>
                  )}
                </div>
              </div>
            )}

            <div className="bg-orange-50 border border-orange-200 rounded-lg p-4 text-xs text-orange-900 flex items-start gap-2">
              <ShieldCheck className="w-4 h-4 flex-shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold mb-1">Capabilities unlocked</div>
                <ul className="list-disc list-inside space-y-0.5">
                  <li>ABHA number generation and linking for patients (POST <code>/api/abdm/abha/generate</code>)</li>
                  <li>Consent-based prescription / lab record exchange (POST <code>/api/abdm/records/share</code>)</li>
                  <li>HFR &amp; HPR registry identity verification</li>
                </ul>
              </div>
            </div>
          </div>
        )}

        <div className="mt-6 flex justify-end">
          <Button
            onClick={save}
            disabled={saving || !hospitalId}
            className="bg-teal-700 hover:bg-teal-800 text-white"
            data-testid="abdm-save-btn"
          >
            {saving ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Save className="w-4 h-4 mr-2" />}
            Save ABDM settings
          </Button>
        </div>
      </Card>
    </div>
  );
}
