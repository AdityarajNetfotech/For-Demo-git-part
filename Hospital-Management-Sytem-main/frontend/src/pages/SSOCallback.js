import { useEffect, useState } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/auth/AuthContext";
import { roleLanding } from "@/auth/landing";
import { Loader2, AlertCircle, CheckCircle2 } from "lucide-react";
import { Card } from "@/components/ui/card";

export default function SSOCallback() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const { setSession } = useAuth();
  const [error, setError] = useState("");
  const [status, setStatus] = useState("Processing single sign-on…");

  useEffect(() => {
    const code = params.get("code");
    if (!code) {
      setError("No SSO code in callback URL.");
      return;
    }
    (async () => {
      try {
        setStatus("Exchanging authentication code…");
        const { data } = await api.post("/sso/exchange-code", { code });
        setStatus("Loading your profile…");
        // Persist token + fetch /me through AuthContext.setSession
        const userData = await setSession(data.access_token);
        setStatus("Redirecting…");
        setTimeout(() => nav(roleLanding(userData), { replace: true }), 400);
      } catch (e) {
        setError(e?.response?.data?.detail || "Authentication failed");
      }
    })();
  }, [params, nav, setSession]);

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 px-4">
        <Card className="p-8 max-w-md w-full" data-testid="sso-callback-error">
          <div className="flex gap-3">
            <AlertCircle className="w-6 h-6 text-rose-600 flex-shrink-0 mt-1" />
            <div>
              <h1 className="font-outfit text-lg font-semibold text-slate-900 mb-1">SSO sign-in failed</h1>
              <p className="text-sm text-slate-700">{error}</p>
              <a href="/login" className="text-sm text-teal-700 hover:underline mt-3 inline-block" data-testid="back-to-login">← Return to login</a>
            </div>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-50 to-teal-50 px-4">
      <Card className="p-8 max-w-md w-full text-center" data-testid="sso-callback-loading">
        <CheckCircle2 className="w-10 h-10 text-teal-600 mx-auto mb-4" />
        <Loader2 className="w-5 h-5 text-teal-700 animate-spin mx-auto mb-3" />
        <div className="text-base font-medium text-slate-900">{status}</div>
        <div className="text-xs text-slate-500 mt-2">Single Sign-On · OIDC</div>
      </Card>
    </div>
  );
}
