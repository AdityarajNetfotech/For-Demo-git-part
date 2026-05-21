import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import {
  KeyRound, Plus, Trash2, Building2, Globe, Mail, ShieldCheck,
  Loader2, AlertCircle, CheckCircle2, ExternalLink, Code2, Activity, XCircle
} from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/auth/AuthContext";

const PRESETS = {
  custom: { label: "Custom OIDC", discovery_template: "" },
  okta: {
    label: "Okta",
    discovery_template: "https://{tenant}.okta.com/.well-known/openid-configuration",
    docs: "https://developer.okta.com/docs/guides/sign-into-web-app-redirect/main/",
  },
  entra: {
    label: "Microsoft Entra (Azure AD)",
    discovery_template: "https://login.microsoftonline.com/{tenant_id}/v2.0/.well-known/openid-configuration",
    docs: "https://learn.microsoft.com/en-us/entra/identity-platform/v2-protocols-oidc",
  },
  google: {
    label: "Google Workspace",
    discovery_template: "https://accounts.google.com/.well-known/openid-configuration",
    docs: "https://developers.google.com/identity/openid-connect/openid-connect",
  },
  auth0: {
    label: "Auth0",
    discovery_template: "https://{tenant}.auth0.com/.well-known/openid-configuration",
    docs: "https://auth0.com/docs/get-started/applications/application-settings",
  },
  keycloak: {
    label: "Keycloak",
    discovery_template: "https://{host}/realms/{realm}/.well-known/openid-configuration",
    docs: "https://www.keycloak.org/docs/latest/securing_apps/#_oidc",
  },
};

const HMS_ROLES = [
  "doctor", "nurse", "hospital_admin", "receptionist",
  "pharmacist", "labtech", "compliance_officer", "insurance",
];

const EMPTY = {
  hospital_id: "",
  preset: "custom",
  issuer: "",
  discovery_url: "",
  client_id: "",
  client_secret: "",
  scopes: ["openid", "email", "profile"],
  allowed_email_domains: "",
  role_claim_path: "groups",
  role_mapping: [{ claim: "", role: "doctor" }],
};

export default function SSOAdmin() {
  const { user } = useAuth();
  const [configs, setConfigs] = useState([]);
  const [hospitals, setHospitals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testReport, setTestReport] = useState(null);

  const testConnection = async () => {
    setTestReport(null);
    if (!form.discovery_url) return toast.error("Discovery URL is required to test");
    setTesting(true);
    try {
      const { data } = await api.post("/sso/configs/test", {
        discovery_url: form.discovery_url,
        client_id: form.client_id || null,
      });
      setTestReport(data);
      if (data.discovery.ok && data.jwks.ok && (data.client.ok !== false)) {
        toast.success("Connection looks good — safe to save.");
      } else if (!data.discovery.ok) {
        toast.error(`Discovery failed: ${data.discovery.error}`);
      } else if (data.client.ok === false) {
        toast.error("Client ID rejected by IdP");
      } else {
        toast.warning("Partial success — review the report below");
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Test failed");
    } finally { setTesting(false); }
  };

  const load = async () => {
    setLoading(true);
    try {
      const [c, h] = await Promise.all([
        api.get("/sso/configs"),
        api.get("/admin/hospitals").catch(() => ({ data: [] })),
      ]);
      setConfigs(c.data);
      setHospitals(h.data || []);
    } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, []);

  const startCreate = () => {
    const fixedHospital = user?.role === "hospital_admin" ? user.hospital_id : "";
    setForm({ ...EMPTY, hospital_id: fixedHospital });
    setTestReport(null);
    setOpen(true);
  };

  const applyPreset = (preset) => {
    setForm((f) => ({ ...f, preset, discovery_url: PRESETS[preset]?.discovery_template || "", issuer: "" }));
  };

  const updateMapping = (idx, field, value) => {
    setForm((f) => {
      const m = [...f.role_mapping];
      m[idx] = { ...m[idx], [field]: value };
      return { ...f, role_mapping: m };
    });
  };

  const addMappingRow = () => setForm((f) => ({ ...f, role_mapping: [...f.role_mapping, { claim: "", role: "doctor" }] }));
  const removeMappingRow = (idx) => setForm((f) => ({ ...f, role_mapping: f.role_mapping.filter((_, i) => i !== idx) }));

  const save = async () => {
    if (!form.hospital_id) return toast.error("Pick a hospital");
    if (!form.discovery_url || !form.client_id || !form.client_secret) {
      return toast.error("Discovery URL, client ID and secret are required");
    }
    const domains = form.allowed_email_domains
      .split(/[,\n\s]+/)
      .map((d) => d.trim().toLowerCase())
      .filter(Boolean);
    if (!domains.length) return toast.error("At least one allowed email domain is required");

    const role_mapping = {};
    form.role_mapping.forEach(({ claim, role }) => {
      if (claim && role) role_mapping[claim] = role;
    });

    setBusy(true);
    try {
      await api.post("/sso/configs", {
        hospital_id: form.hospital_id,
        issuer: form.issuer || form.discovery_url.replace(/\/\.well-known\/.*$/, ""),
        discovery_url: form.discovery_url,
        client_id: form.client_id,
        client_secret: form.client_secret,
        scopes: form.scopes,
        allowed_email_domains: domains,
        role_claim_path: form.role_claim_path,
        role_mapping,
      });
      toast.success(`SSO config saved for ${form.hospital_id}`);
      setOpen(false);
      await load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Save failed");
    } finally { setBusy(false); }
  };

  const remove = async (hospital_id) => {
    if (!window.confirm(`Remove SSO config for ${hospital_id}? Existing JWTs stay valid; only future SSO sign-ins are blocked.`)) return;
    try {
      await api.delete(`/sso/configs/${hospital_id}`);
      toast.success("Removed");
      await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Failed"); }
  };

  return (
    <div className="space-y-6 fade-up max-w-5xl mx-auto" data-testid="sso-admin-page">
      <div className="flex items-end justify-between gap-3 flex-wrap">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Single Sign-On (OIDC)</h1>
          <p className="text-sm text-slate-500 mt-1">Configure per-hospital identity provider · Okta · Entra · Google · Auth0 · Keycloak</p>
        </div>
        <Button onClick={startCreate} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="new-sso-btn">
          <Plus className="w-4 h-4 mr-2" />New SSO Config
        </Button>
      </div>

      {loading ? (
        <div className="text-slate-500 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</div>
      ) : configs.length === 0 ? (
        <Card className="p-10 text-center bg-white" data-testid="sso-empty">
          <ShieldCheck className="w-12 h-12 text-slate-300 mx-auto mb-3" />
          <div className="font-outfit text-lg font-medium text-slate-900">No SSO configurations yet</div>
          <p className="text-sm text-slate-500 mt-1 max-w-md mx-auto">Add your first OIDC provider to enable hospital staff to sign in with their corporate identity.</p>
          <Button onClick={startCreate} className="bg-teal-700 hover:bg-teal-800 text-white mt-4">
            <Plus className="w-4 h-4 mr-2" />Add OIDC Provider
          </Button>
        </Card>
      ) : (
        <div className="space-y-3">
          {configs.map((c) => (
            <Card key={c.hospital_id} className="p-5 bg-white" data-testid={`sso-row-${c.hospital_id}`}>
              <div className="flex items-start justify-between gap-4 flex-wrap">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <Building2 className="w-4 h-4 text-teal-600" />
                    <h3 className="font-outfit text-lg font-medium text-slate-900">{c.hospital_id}</h3>
                    <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200">
                      <CheckCircle2 className="w-3 h-3 mr-1" />Enabled
                    </Badge>
                  </div>
                  <div className="text-xs font-mono text-slate-500 mt-1 break-all flex items-center gap-1.5">
                    <Globe className="w-3 h-3 flex-shrink-0" />{c.issuer}
                  </div>
                  <div className="flex flex-wrap gap-1.5 mt-2 items-center">
                    <span className="text-xs text-slate-500"><Mail className="inline w-3 h-3 mr-1" />Domains:</span>
                    {(c.allowed_email_domains || []).map((d) => (
                      <code key={d} className="font-mono text-[11px] bg-slate-100 text-slate-700 px-1.5 py-0.5 rounded">{d}</code>
                    ))}
                  </div>
                  {c.role_mapping && Object.keys(c.role_mapping).length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mt-1.5 items-center">
                      <span className="text-xs text-slate-500"><Code2 className="inline w-3 h-3 mr-1" />Role mapping:</span>
                      {Object.entries(c.role_mapping).map(([claim, role]) => (
                        <code key={claim} className="font-mono text-[11px] bg-teal-50 text-teal-800 border border-teal-200 px-1.5 py-0.5 rounded">{claim}→{role}</code>
                      ))}
                    </div>
                  )}
                </div>
                <Button
                  size="sm" variant="outline"
                  onClick={() => remove(c.hospital_id)}
                  className="text-rose-700 hover:bg-rose-50"
                  data-testid={`delete-${c.hospital_id}`}
                >
                  <Trash2 className="w-3.5 h-3.5 mr-1.5" />Remove
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto" data-testid="sso-dialog">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <KeyRound className="w-5 h-5 text-teal-600" /> New OIDC SSO Configuration
            </DialogTitle>
          </DialogHeader>

          <div className="space-y-4 mt-2">
            <div>
              <Label>Hospital</Label>
              {user?.role === "hospital_admin" ? (
                <Input value={form.hospital_id} disabled className="font-mono mt-1" />
              ) : (
                <Select value={form.hospital_id} onValueChange={(v) => setForm({ ...form, hospital_id: v })}>
                  <SelectTrigger className="mt-1" data-testid="sso-hospital-select"><SelectValue placeholder="Select hospital" /></SelectTrigger>
                  <SelectContent>
                    {hospitals.length === 0 ? (
                      <SelectItem value="h-meridian-bgl">h-meridian-bgl</SelectItem>
                    ) : hospitals.map((h) => (
                      <SelectItem key={h.id} value={h.id}>{h.name} · {h.id}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </div>

            <div>
              <Label>Identity Provider</Label>
              <Select value={form.preset} onValueChange={applyPreset}>
                <SelectTrigger className="mt-1" data-testid="sso-preset-select"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {Object.entries(PRESETS).map(([k, v]) => <SelectItem key={k} value={k}>{v.label}</SelectItem>)}
                </SelectContent>
              </Select>
              {PRESETS[form.preset]?.docs && (
                <a href={PRESETS[form.preset].docs} target="_blank" rel="noreferrer"
                   className="text-xs text-teal-700 hover:underline mt-1.5 inline-flex items-center gap-1">
                  Setup guide <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </div>

            <div>
              <Label>OIDC Discovery URL</Label>
              <Input
                value={form.discovery_url}
                onChange={(e) => setForm({ ...form, discovery_url: e.target.value })}
                placeholder="https://your-idp/.well-known/openid-configuration"
                className="font-mono text-xs mt-1"
                data-testid="sso-discovery-input"
              />
              {PRESETS[form.preset]?.discovery_template && (
                <p className="text-[11px] text-slate-500 mt-1">Replace <code className="font-mono">{`{tenant}`}</code> / <code className="font-mono">{`{realm}`}</code> with your values.</p>
              )}
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label>Client ID</Label>
                <Input value={form.client_id} onChange={(e) => setForm({ ...form, client_id: e.target.value })} className="font-mono mt-1" data-testid="sso-client-id" />
              </div>
              <div>
                <Label>Client Secret</Label>
                <Input type="password" value={form.client_secret} onChange={(e) => setForm({ ...form, client_secret: e.target.value })} className="font-mono mt-1" data-testid="sso-client-secret" />
              </div>
            </div>

            <div>
              <Label>Allowed email domains <span className="text-xs text-slate-500 font-normal">(comma-separated)</span></Label>
              <Input
                value={form.allowed_email_domains}
                onChange={(e) => setForm({ ...form, allowed_email_domains: e.target.value })}
                placeholder="aurora-hospital.com, aurora-clinic.org"
                className="mt-1"
                data-testid="sso-domains"
              />
              <p className="text-[11px] text-slate-500 mt-1">Only users whose email matches these domains will be auto-provisioned.</p>
            </div>

            <div>
              <Label>Role claim path <span className="text-xs text-slate-500 font-normal">(dotted path in ID token)</span></Label>
              <Input
                value={form.role_claim_path}
                onChange={(e) => setForm({ ...form, role_claim_path: e.target.value })}
                placeholder="groups · realm_access.roles · custom:roles"
                className="font-mono mt-1"
                data-testid="sso-role-path"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-2">
                <Label>Role mapping <span className="text-xs text-slate-500 font-normal">(IdP claim value → HMS role)</span></Label>
                <Button size="sm" variant="outline" onClick={addMappingRow} type="button" data-testid="add-mapping-btn">
                  <Plus className="w-3 h-3 mr-1" />Add row
                </Button>
              </div>
              <div className="space-y-2">
                {form.role_mapping.map((m, i) => (
                  <div key={i} className="flex gap-2 items-center" data-testid={`mapping-row-${i}`}>
                    <Input
                      value={m.claim}
                      onChange={(e) => updateMapping(i, "claim", e.target.value)}
                      placeholder="DOCTOR_GROUP"
                      className="font-mono flex-1"
                    />
                    <span className="text-slate-400">→</span>
                    <Select value={m.role} onValueChange={(v) => updateMapping(i, "role", v)}>
                      <SelectTrigger className="w-[180px]"><SelectValue /></SelectTrigger>
                      <SelectContent>{HMS_ROLES.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}</SelectContent>
                    </Select>
                    <Button size="sm" variant="ghost" onClick={() => removeMappingRow(i)} className="text-rose-600 hover:bg-rose-50" type="button">
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                ))}
              </div>
              <p className="text-[11px] text-slate-500 mt-1">Unmapped users default to <code className="font-mono">doctor</code>.</p>
            </div>

            {testReport && (
              <Card className="p-4 bg-slate-50 border-slate-200" data-testid="sso-test-report">
                <div className="flex items-center gap-2 mb-3">
                  <Activity className="w-4 h-4 text-teal-600" />
                  <span className="font-outfit font-semibold text-slate-900 text-sm">Connection Report</span>
                </div>
                <ul className="space-y-2 text-xs">
                  <li className="flex items-start gap-2" data-testid="report-discovery">
                    {testReport.discovery.ok
                      ? <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0 mt-0.5" />
                      : <XCircle className="w-4 h-4 text-rose-600 flex-shrink-0 mt-0.5" />}
                    <div className="min-w-0">
                      <div className="font-medium text-slate-800">Discovery document</div>
                      {testReport.discovery.ok ? (
                        <div className="text-slate-500">
                          ✓ authorization · ✓ token · ✓ jwks_uri
                        </div>
                      ) : (
                        <div className="text-rose-700 font-mono break-all">{testReport.discovery.error}</div>
                      )}
                    </div>
                  </li>
                  <li className="flex items-start gap-2" data-testid="report-jwks">
                    {testReport.jwks.ok
                      ? <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0 mt-0.5" />
                      : <XCircle className="w-4 h-4 text-rose-600 flex-shrink-0 mt-0.5" />}
                    <div className="min-w-0">
                      <div className="font-medium text-slate-800">JWKS reachability</div>
                      {testReport.jwks.ok
                        ? <div className="text-slate-500">{testReport.jwks.key_count} signing keys retrieved</div>
                        : <div className="text-rose-700 font-mono break-all">{testReport.jwks.error}</div>}
                    </div>
                  </li>
                  <li className="flex items-start gap-2" data-testid="report-client">
                    {testReport.client.ok === true
                      ? <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0 mt-0.5" />
                      : testReport.client.ok === false
                        ? <XCircle className="w-4 h-4 text-rose-600 flex-shrink-0 mt-0.5" />
                        : <AlertCircle className="w-4 h-4 text-amber-500 flex-shrink-0 mt-0.5" />}
                    <div className="min-w-0">
                      <div className="font-medium text-slate-800">Client ID</div>
                      {testReport.client.ok === true && <div className="text-slate-500">Recognised by IdP</div>}
                      {testReport.client.ok === false && <div className="text-rose-700">{testReport.client.error}</div>}
                      {testReport.client.ok === null && (
                        <div className="text-amber-700">{testReport.client.error || "Not tested — provide client_id to verify"}</div>
                      )}
                    </div>
                  </li>
                </ul>
              </Card>
            )}

            <div className="bg-amber-50 border border-amber-200 rounded p-3 text-xs flex gap-2 items-start">
              <AlertCircle className="w-4 h-4 text-amber-700 flex-shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-amber-900 mb-0.5">Configure your IdP redirect URL</div>
                <code className="font-mono text-amber-900 break-all">{window.location.origin}/api/sso/oidc/{form.hospital_id || "{hospital_id}"}/callback</code>
              </div>
            </div>
          </div>

          <DialogFooter className="mt-4 gap-2">
            <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button
              variant="outline"
              onClick={testConnection}
              disabled={testing || !form.discovery_url}
              className="border-teal-200 text-teal-700 hover:bg-teal-50"
              data-testid="sso-test-btn"
            >
              {testing ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Activity className="w-4 h-4 mr-2" />}
              Test Connection
            </Button>
            <Button onClick={save} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="sso-save-btn">
              {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <CheckCircle2 className="w-4 h-4 mr-2" />}
              Save Configuration
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
