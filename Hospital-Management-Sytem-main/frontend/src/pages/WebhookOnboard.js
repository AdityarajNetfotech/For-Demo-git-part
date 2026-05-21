import { useState, useEffect } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, API } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Webhook, ArrowRight, ArrowLeft, CheckCircle2, Copy, Code2,
  Send, Loader2, ShieldCheck, Sparkles
} from "lucide-react";
import { toast } from "sonner";

const ALL_EVENTS = [
  { id: "patient.created",            desc: "Fired when a new patient record is registered." },
  { id: "prescription.created",       desc: "Fired when a doctor writes a new prescription." },
  { id: "lab.dispatched",             desc: "Fired when a lab result is dispatched to the patient." },
  { id: "ai.diagnosis.acknowledged",  desc: "Fired when a radiologist signs off on an AI vision read." },
];

const PY_SNIPPET = `# verify_meridian_webhook.py
import hmac, hashlib, json, os
from flask import Flask, request, abort

# Hash your stored signing secret ONCE — Meridian signs with the SHA-256 of the secret as the HMAC key.
SECRET     = os.environ["MERIDIAN_WEBHOOK_SECRET"]            # whsec_...
SECRET_KEY = hashlib.sha256(SECRET.encode()).hexdigest().encode()

app = Flask(__name__)

@app.post("/webhooks/meridian")
def receive():
    raw = request.get_data()
    received = request.headers.get("X-FHIR-Signature", "")
    expected = hmac.new(SECRET_KEY, raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received, expected):
        abort(401, "Invalid signature")
    payload = json.loads(raw)
    print("Event:", payload["event"], "· FHIR:", payload["resource"]["resourceType"])
    return {"ok": True}, 200
`;

const NODE_SNIPPET = `// verify-meridian-webhook.js  (Express)
import crypto from "node:crypto";
import express from "express";

const SECRET     = process.env.MERIDIAN_WEBHOOK_SECRET;       // whsec_...
const SECRET_KEY = crypto.createHash("sha256").update(SECRET).digest("hex");

const app = express();
app.post("/webhooks/meridian",
  express.raw({ type: "application/json" }),
  (req, res) => {
    const received = req.headers["x-fhir-signature"];
    const expected = crypto.createHmac("sha256", SECRET_KEY)
                           .update(req.body).digest("hex");
    if (received !== expected) return res.status(401).send("bad sig");
    const { event, resource } = JSON.parse(req.body.toString());
    console.log("Event:", event, "· FHIR:", resource.resourceType);
    res.json({ ok: true });
  }
);
app.listen(3000);
`;

export default function WebhookOnboard() {
  const nav = useNavigate();
  const [step, setStep] = useState(1);
  const [busy, setBusy] = useState(false);

  const [form, setForm] = useState({
    name: "", url: "", events: ["patient.created"],
  });
  const [created, setCreated] = useState(null);   // { id, signing_secret, ... }
  const [snippet, setSnippet] = useState("python");
  const [testResult, setTestResult] = useState(null);
  const [testing, setTesting] = useState(false);

  const toggleEvent = (e) => setForm((f) => ({
    ...f, events: f.events.includes(e) ? f.events.filter(x => x !== e) : [...f.events, e],
  }));

  const register = async () => {
    if (!form.name || !form.url) return toast.error("Name and URL are required");
    if (!form.events.length) return toast.error("Subscribe to at least one event");
    setBusy(true);
    try {
      const { data } = await api.post("/webhooks", form);
      setCreated(data);
      setStep(2);
      toast.success(`Webhook registered · ${data.id}`);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to register");
    } finally { setBusy(false); }
  };

  const sendTest = async () => {
    if (!created) return;
    setTesting(true);
    setTestResult(null);
    try {
      const { data } = await api.post("/webhooks/test", {
        wid: created.id, event: form.events[0],
      });
      setTestResult(data);
    } catch (e) {
      setTestResult({ ok: false, error: e?.response?.data?.detail || "Test failed" });
    } finally { setTesting(false); }
  };

  const cancelRegistration = async () => {
    if (!created) { setStep(1); return; }
    if (!window.confirm("Discard this webhook registration? The endpoint will be removed.")) return;
    try {
      await api.delete(`/webhooks/${created.id}`);
      toast.success("Registration cancelled · webhook removed");
    } catch { /* still reset */ }
    setCreated(null);
    setTestResult(null);
    setStep(1);
  };

  // Best-effort cleanup if the user navigates away or closes the tab without finishing.
  // The hook is created on Step 1 commit; if they never reach a successful test, drop it.
  useEffect(() => {
    const cleanup = () => {
      if (created && !testResult?.ok) {
        // navigator.sendBeacon would be ideal but our backend requires Bearer auth.
        // Best effort: a synchronous fetch with keepalive.
        const token = localStorage.getItem("hms_token");
        try {
          fetch(`${API}/api/webhooks/${created.id}`, {
            method: "DELETE",
            headers: { Authorization: `Bearer ${token}` },
            keepalive: true,
          });
        } catch { /* ignore */ }
      }
    };
    window.addEventListener("beforeunload", cleanup);
    return () => window.removeEventListener("beforeunload", cleanup);
  }, [created, testResult]);

  const copy = (s, label = "Copied") => {
    navigator.clipboard.writeText(s);
    toast.success(label);
  };

  const downloadSnippet = () => {
    const filename = snippet === "python" ? "verify_meridian_webhook.py" : "verify-meridian-webhook.js";
    const body = snippet === "python" ? PY_SNIPPET : NODE_SNIPPET;
    const blob = new Blob([body], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename; a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6 fade-up max-w-4xl mx-auto" data-testid="webhook-onboard-page">
      <div className="flex items-end justify-between gap-4 flex-wrap">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Partner Onboarding</h1>
          <p className="text-sm text-slate-500 mt-1">Connect your system to Meridian in 3 steps · HMAC-signed FHIR events</p>
        </div>
        <Link to="/webhooks" className="text-sm text-teal-700 hover:underline" data-testid="back-to-list">← Back to webhooks</Link>
      </div>

      {/* Stepper */}
      <div className="flex items-center justify-between gap-2" data-testid="stepper">
        {[
          { n: 1, label: "Register endpoint" },
          { n: 2, label: "Verify signature" },
          { n: 3, label: "Send test event" },
        ].map((s, i, arr) => (
          <div key={s.n} className="flex-1 flex items-center gap-3">
            <div className={`flex items-center gap-2.5 ${step >= s.n ? "" : "opacity-50"}`}>
              <div className={`w-8 h-8 rounded-full grid place-items-center font-outfit font-semibold text-sm ${
                step > s.n ? "bg-emerald-600 text-white" :
                step === s.n ? "bg-teal-600 text-white" :
                "bg-slate-200 text-slate-500"
              }`}>
                {step > s.n ? <CheckCircle2 className="w-4 h-4" /> : s.n}
              </div>
              <div className="text-sm font-medium text-slate-700 hidden sm:block">{s.label}</div>
            </div>
            {i < arr.length - 1 && <div className={`flex-1 h-px ${step > s.n ? "bg-emerald-300" : "bg-slate-200"}`} />}
          </div>
        ))}
      </div>

      {/* Step 1 — Register */}
      {step === 1 && (
        <Card className="p-6 bg-white space-y-4" data-testid="step-1">
          <div className="flex items-center gap-2">
            <Webhook className="w-5 h-5 text-teal-600" />
            <h3 className="font-outfit text-lg font-medium text-slate-900">Step 1 · Register your endpoint</h3>
          </div>
          <div>
            <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold">Partner Name</label>
            <Input
              value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              placeholder="Aurora Specialty Hospital — Production"
              data-testid="onboard-name"
            />
          </div>
          <div>
            <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold">Endpoint URL</label>
            <Input
              value={form.url} onChange={(e) => setForm((f) => ({ ...f, url: e.target.value }))}
              placeholder="https://api.partner.example.com/webhooks/meridian"
              data-testid="onboard-url"
            />
            <p className="text-xs text-slate-500 mt-1">Must be HTTPS in production. Use https://httpbin.org/post for sandbox.</p>
          </div>
          <div>
            <label className="text-xs uppercase tracking-widest text-slate-600 font-semibold mb-2 block">Subscribe to events</label>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {ALL_EVENTS.map((e) => {
                const on = form.events.includes(e.id);
                return (
                  <button key={e.id} type="button" onClick={() => toggleEvent(e.id)}
                    data-testid={`onboard-event-${e.id}`}
                    className={`text-left p-3 rounded-lg border transition ${
                      on ? "bg-teal-50 border-teal-300" : "bg-white border-slate-200 hover:border-slate-300"
                    }`}>
                    <div className="flex items-center gap-2">
                      <div className={`w-4 h-4 rounded border-2 grid place-items-center ${on ? "bg-teal-600 border-teal-600" : "border-slate-300"}`}>
                        {on && <CheckCircle2 className="w-3 h-3 text-white" />}
                      </div>
                      <code className="text-xs font-mono text-slate-900">{e.id}</code>
                    </div>
                    <div className="text-xs text-slate-600 mt-1.5 ml-6">{e.desc}</div>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="flex justify-end pt-2">
            <Button onClick={register} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="onboard-register-btn">
              {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <ArrowRight className="w-4 h-4 mr-2" />}
              Register & Continue
            </Button>
          </div>
        </Card>
      )}

      {/* Step 2 — Verify signature */}
      {step === 2 && created && (
        <Card className="p-6 bg-white space-y-4" data-testid="step-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-teal-600" />
            <h3 className="font-outfit text-lg font-medium text-slate-900">Step 2 · Verify the HMAC signature</h3>
          </div>

          <div className="p-4 rounded-lg bg-amber-50 border border-amber-200">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div>
                <div className="text-xs uppercase tracking-widest text-amber-900 font-semibold mb-1">Signing Secret · shown ONCE</div>
                <code className="font-mono text-sm text-amber-950 break-all" data-testid="onboard-secret">{created.signing_secret}</code>
              </div>
              <Button size="sm" variant="outline" onClick={() => copy(created.signing_secret, "Secret copied")} data-testid="copy-secret-btn">
                <Copy className="w-3.5 h-3.5 mr-1.5" />Copy
              </Button>
            </div>
            <p className="text-xs text-amber-900 mt-2">Store it as <code className="bg-amber-100 px-1 rounded">MERIDIAN_WEBHOOK_SECRET</code> in your environment. It cannot be retrieved later.</p>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <Code2 className="w-4 h-4 text-slate-600" />
                <span className="text-sm font-medium text-slate-700">Verification snippet</span>
              </div>
              <div className="flex gap-1">
                {["python", "node"].map((lang) => (
                  <button key={lang} onClick={() => setSnippet(lang)}
                    data-testid={`snippet-${lang}`}
                    className={`text-xs px-3 py-1.5 rounded border ${
                      snippet === lang ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                    }`}>
                    {lang === "python" ? "Python · Flask" : "Node · Express"}
                  </button>
                ))}
              </div>
            </div>
            <div className="relative">
              <pre className="bg-slate-900 text-slate-100 text-xs p-4 rounded-lg overflow-x-auto font-mono leading-relaxed" data-testid="snippet-code">
                <code>{snippet === "python" ? PY_SNIPPET : NODE_SNIPPET}</code>
              </pre>
              <div className="absolute top-2 right-2 flex gap-1.5">
                <Button size="sm" variant="outline" onClick={() => copy(snippet === "python" ? PY_SNIPPET : NODE_SNIPPET, "Code copied")}
                  className="h-7 text-xs bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700" data-testid="copy-snippet-btn">
                  <Copy className="w-3 h-3 mr-1" />Copy
                </Button>
                <Button size="sm" variant="outline" onClick={downloadSnippet}
                  className="h-7 text-xs bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700" data-testid="download-snippet-btn">
                  Download
                </Button>
              </div>
            </div>
            <p className="text-xs text-slate-500 mt-2">
              Each delivery includes <code className="bg-slate-100 px-1 rounded">X-FHIR-Signature</code> (hex SHA-256 HMAC) and
              <code className="bg-slate-100 px-1 rounded ml-1">X-FHIR-Event</code> headers. Reject any request whose computed signature doesn't match.
            </p>
          </div>

          <div className="flex justify-between pt-2">
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => setStep(1)} data-testid="step-back-btn">
                <ArrowLeft className="w-4 h-4 mr-2" />Back
              </Button>
              <Button variant="ghost" onClick={cancelRegistration} className="text-rose-700 hover:bg-rose-50" data-testid="onboard-cancel-btn">
                Cancel & Remove
              </Button>
            </div>
            <Button onClick={() => setStep(3)} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="step-next-btn">
              I've added verification<ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          </div>
        </Card>
      )}

      {/* Step 3 — Send test event */}
      {step === 3 && created && (
        <Card className="p-6 bg-white space-y-4" data-testid="step-3">
          <div className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-teal-600" />
            <h3 className="font-outfit text-lg font-medium text-slate-900">Step 3 · Send a verified test event</h3>
          </div>

          <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-sm space-y-1">
            <div className="flex justify-between gap-2">
              <span className="text-slate-500">Endpoint</span>
              <code className="font-mono text-slate-900 break-all">{created.url}</code>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-slate-500">Webhook ID</span>
              <code className="font-mono text-slate-900">{created.id}</code>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-slate-500">Test event</span>
              <code className="font-mono text-slate-900">{form.events[0]}</code>
            </div>
          </div>

          {testResult && (
            <div className={`p-4 rounded-lg border ${
              testResult.ok ? "bg-emerald-50 border-emerald-200" : "bg-rose-50 border-rose-200"
            }`} data-testid="test-result">
              <div className="flex items-center gap-2">
                {testResult.ok ? <CheckCircle2 className="w-5 h-5 text-emerald-700" /> : <Webhook className="w-5 h-5 text-rose-700" />}
                <span className={`font-outfit font-semibold ${testResult.ok ? "text-emerald-900" : "text-rose-900"}`}>
                  {testResult.ok ? "Verified delivery" : "Delivery failed"}
                </span>
                <Badge variant="outline" className={testResult.ok ? "bg-emerald-100 text-emerald-800 border-emerald-300" : "bg-rose-100 text-rose-800 border-rose-300"}>
                  HTTP {testResult.status_code || "—"}
                </Badge>
              </div>
              {testResult.error && <div className="text-xs text-rose-800 mt-2 font-mono">{testResult.error}</div>}
              {testResult.ok && (
                <div className="text-xs text-emerald-800 mt-2">Your endpoint validated the HMAC signature and returned 2xx. You're ready to receive live events.</div>
              )}
            </div>
          )}

          <div className="flex justify-between pt-2">
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => setStep(2)}>
                <ArrowLeft className="w-4 h-4 mr-2" />Back
              </Button>
              {!testResult?.ok && (
                <Button variant="ghost" onClick={cancelRegistration} className="text-rose-700 hover:bg-rose-50">
                  Cancel & Remove
                </Button>
              )}
            </div>
            <div className="flex gap-2">
              <Button onClick={sendTest} disabled={testing} className="bg-slate-900 hover:bg-slate-800 text-white" data-testid="send-test-btn">
                {testing ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Send className="w-4 h-4 mr-2" />}
                Send Test Event
              </Button>
              {testResult?.ok && (
                <Button onClick={() => nav("/webhooks")} className="bg-emerald-600 hover:bg-emerald-700 text-white" data-testid="finish-onboard-btn">
                  <CheckCircle2 className="w-4 h-4 mr-2" />Finish
                </Button>
              )}
            </div>
          </div>
        </Card>
      )}

      {/* Reference card always visible */}
      <Card className="p-5 bg-slate-50 border-slate-200" data-testid="api-reference">
        <div className="font-outfit font-semibold text-slate-900 mb-3 flex items-center gap-2">
          <Code2 className="w-4 h-4 text-slate-600" />API & Header Reference
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div>
            <div className="uppercase tracking-widest text-slate-500 font-semibold mb-1.5">Outbound headers (we send)</div>
            <ul className="space-y-1.5 font-mono text-slate-700">
              <li><span className="text-teal-700">X-FHIR-Signature</span> · hex SHA-256 HMAC of raw body</li>
              <li><span className="text-teal-700">X-FHIR-Event</span> · event name e.g. patient.created</li>
              <li><span className="text-teal-700">Content-Type</span> · application/json</li>
              <li><span className="text-teal-700">User-Agent</span> · MeridianHMS-Webhook/1.0</li>
            </ul>
          </div>
          <div>
            <div className="uppercase tracking-widest text-slate-500 font-semibold mb-1.5">Endpoints (you call)</div>
            <ul className="space-y-1.5 font-mono text-slate-700">
              <li><span className="text-emerald-700">POST</span> /api/webhooks · register</li>
              <li><span className="text-emerald-700">GET</span> /api/webhooks · list</li>
              <li><span className="text-emerald-700">POST</span> /api/webhooks/test · trigger test</li>
              <li><span className="text-rose-700">DELETE</span> /api/webhooks/{"{wid}"} · remove</li>
            </ul>
          </div>
        </div>
        <div className="mt-3 pt-3 border-t border-slate-200">
          <div className="uppercase tracking-widest text-slate-500 font-semibold text-xs mb-1.5">Skip the boilerplate · official SDKs</div>
          <div className="flex flex-wrap gap-2 text-xs">
            <code className="font-mono bg-slate-900 text-slate-100 px-2 py-1 rounded">npm install @meridian/webhook-verifier</code>
            <code className="font-mono bg-slate-900 text-slate-100 px-2 py-1 rounded">pip install meridian-webhook-verifier</code>
          </div>
          <p className="text-xs text-slate-500 mt-2">Single-import HMAC verification middleware for Express, Flask, and FastAPI. Constant-time comparison built in. MIT licensed.</p>
        </div>
        <div className="text-xs text-slate-500 mt-3 pt-3 border-t border-slate-200">
          Base URL · <code className="font-mono text-slate-700">{API}</code>
        </div>
      </Card>
    </div>
  );
}
