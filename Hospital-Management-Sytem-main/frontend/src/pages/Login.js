import { useState, useEffect } from "react";
import { useAuth } from "@/auth/AuthContext";
import { roleLanding } from "@/auth/landing";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toast } from "sonner";
import { Crown, Building2, Stethoscope, HeartPulse, User, ClipboardList, Pill, Shield, FlaskConical, Loader2, ShieldCheck, Globe, KeyRound } from "lucide-react";
import { useTranslation } from "react-i18next";
import i18n, { LANGUAGES, i18nAutoDetected } from "@/i18n";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, API } from "@/lib/api";

const ROLE_CHIPS = [
  { username: "superadmin",  password: "SuperAdmin@123", label: "Super Admin",   icon: Crown,         color: "from-violet-500 to-fuchsia-500" },
  { username: "admin",       password: "Admin@123",      label: "Hospital Admin",icon: Building2,     color: "from-teal-500 to-cyan-500" },
  { username: "doctor",      password: "Doctor@123",     label: "Doctor",        icon: Stethoscope,   color: "from-sky-500 to-blue-500" },
  { username: "nurse",       password: "Nurse@123",      label: "Nurse",         icon: HeartPulse,    color: "from-rose-500 to-pink-500" },
  { username: "patient",     password: "Patient@123",    label: "Patient",       icon: User,          color: "from-emerald-500 to-teal-500" },
  { username: "receptionist",password: "Reception@123",  label: "Receptionist",  icon: ClipboardList, color: "from-amber-500 to-orange-500" },
  { username: "pharmacist",  password: "Pharma@123",     label: "Pharmacist",    icon: Pill,          color: "from-indigo-500 to-purple-500" },
  { username: "insurance",   password: "Insurance@123",  label: "Insurance",     icon: Shield,        color: "from-slate-600 to-slate-800" },
  { username: "labtech",     password: "Lab@123",        label: "Lab Tech",      icon: FlaskConical,  color: "from-lime-500 to-green-500" },
  { username: "compliance",  password: "Compliance@123", label: "Compliance",    icon: ShieldCheck,   color: "from-emerald-600 to-teal-700" },
];

export default function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const { t } = useTranslation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [lang, setLang] = useState(i18n.language || "en");
  const [sso, setSso] = useState(null);          // { available, hospital_id, issuer_label }
  const [ssoChecking, setSsoChecking] = useState(false);

  // Debounce-check SSO availability whenever username looks like an email
  useEffect(() => {
    if (!username.includes("@")) { setSso(null); return; }
    const t = setTimeout(async () => {
      setSsoChecking(true);
      try {
        const { data } = await api.post("/sso/check-availability", { email: username });
        setSso(data.available ? data : null);
      } catch { setSso(null); }
      finally { setSsoChecking(false); }
    }, 350);
    return () => clearTimeout(t);
  }, [username]);

  const ssoSignIn = () => {
    if (!sso?.hospital_id) return;
    // API constant already includes /api — don't double-prefix
    window.location.href = `${API}/sso/oidc/${sso.hospital_id}/login`;
  };

  const switchLang = (code) => {
    setLang(code);
    i18n.changeLanguage(code);
    localStorage.setItem("hms_lang", code);
  };

  // One-time toast when locale was auto-detected from navigator.language on first visit.
  useEffect(() => {
    if (i18nAutoDetected && !sessionStorage.getItem("hms_lang_toast_shown")) {
      const friendly = LANGUAGES.find((l) => l.code === i18nAutoDetected)?.label || i18nAutoDetected;
      toast.info(t("i18n.auto_detected", { lang: friendly }), { duration: 6000 });
      sessionStorage.setItem("hms_lang_toast_shown", "1");
    }
  }, [t]);

  const submit = async (u, p) => {
    setBusy(true);
    try {
      const userData = await login(u, p);
      toast.success(`Welcome, ${u}`);
      nav(roleLanding(userData));
    } catch (e) {
      const msg = e?.response?.data?.detail || "Login failed";
      toast.error(typeof msg === "string" ? msg : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen relative" data-testid="login-page">
      {/* Background image with overlay */}
      <div
        className="absolute inset-0 bg-cover bg-center"
        style={{ backgroundImage: `url('https://images.unsplash.com/photo-1769147555720-71fc71bfc216?crop=entropy&cs=srgb&fm=jpg&q=85')` }}
      />
      <div className="absolute inset-0 bg-slate-900/70 backdrop-blur-sm" />

      <div className="relative min-h-screen flex items-center justify-center px-4 py-10">
        {/* Floating language switcher — top right */}
        <div className="absolute top-5 right-5 z-10">
          <Select value={lang} onValueChange={switchLang}>
            <SelectTrigger
              data-testid="login-lang-switcher"
              className="bg-white/10 border-white/20 text-white backdrop-blur-md hover:bg-white/20 w-[140px] h-9 text-sm"
            >
              <Globe className="w-3.5 h-3.5 mr-2 opacity-70" />
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {LANGUAGES.map((l) => (
                <SelectItem key={l.code} value={l.code} data-testid={`login-lang-${l.code}`}>
                  {l.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="w-full max-w-5xl grid lg:grid-cols-[1.1fr,1fr] gap-8">
          {/* Left brand */}
          <div className="hidden lg:flex flex-col justify-between text-white py-6">
            <div>
              <div className="flex items-center gap-3">
                <div className="w-11 h-11 rounded-xl bg-teal-500 grid place-items-center">
                  <HeartPulse className="w-6 h-6" />
                </div>
                <div>
                  <div className="font-outfit text-2xl font-semibold tracking-tight">Meridian HMS</div>
                  <div className="text-sm text-slate-300">{t("login.title")}</div>
                </div>
              </div>
              <h1 className="font-outfit text-4xl xl:text-5xl font-semibold leading-tight mt-12 tracking-tight">
                {(() => {
                  const full = t("login.tagline");
                  const emph = t("login.tagline_emphasis");
                  const idx = full.indexOf(emph);
                  if (idx === -1) return full;
                  return (
                    <>
                      {full.slice(0, idx)}
                      <span className="text-teal-300">{emph}</span>
                      {full.slice(idx + emph.length)}
                    </>
                  );
                })()}
              </h1>
              <p className="text-slate-300 mt-4 max-w-md leading-relaxed">
                {t("login.tagline_blurb")}
              </p>
            </div>
            <div className="text-xs text-slate-400 mt-8">{t("login.compliance_badge")} · <a href="/status" className="text-teal-300 hover:text-teal-200" data-testid="status-link">System status</a></div>
          </div>

          {/* Right card */}
          <div className="bg-white rounded-2xl shadow-2xl p-7 md:p-8" data-testid="login-card">
            <h2 className="font-outfit text-2xl font-semibold text-slate-900">{t("login.signin")}</h2>
            <p className="text-sm text-slate-500 mt-1">{t("login.quick_access")}</p>

            <form
              onSubmit={(e) => { e.preventDefault(); submit(username, password); }}
              className="mt-6 space-y-4"
            >
              <div>
                <Label htmlFor="username" className="text-slate-700">{t("login.username")}</Label>
                <Input
                  id="username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="e.g. doctor"
                  data-testid="login-username-input"
                  className="mt-1.5"
                />
              </div>
              <div>
                <Label htmlFor="password" className="text-slate-700">{t("login.password")}</Label>
                <Input
                  id="password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  data-testid="login-password-input"
                  className="mt-1.5"
                />
              </div>
              <Button
                type="submit"
                disabled={busy || !username || !password}
                className="w-full bg-teal-700 hover:bg-teal-800 text-white"
                data-testid="login-submit-btn"
              >
                {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : null}
                {t("login.signin")}
              </Button>

              {sso?.available && (
                <div className="rounded-lg border border-teal-200 bg-teal-50/60 p-3 mt-1" data-testid="sso-banner">
                  <div className="flex items-start gap-2">
                    <KeyRound className="w-4 h-4 text-teal-700 mt-0.5 flex-shrink-0" />
                    <div className="flex-1 min-w-0">
                      <div className="text-xs font-semibold text-teal-900">Single Sign-On available</div>
                      <div className="text-[11px] text-teal-700 truncate">via {sso.issuer_label}</div>
                    </div>
                  </div>
                  <Button
                    type="button"
                    onClick={ssoSignIn}
                    className="w-full bg-slate-900 hover:bg-slate-800 text-white mt-2 h-9"
                    data-testid="sso-signin-btn"
                  >
                    <KeyRound className="w-3.5 h-3.5 mr-1.5" />
                    Sign in with your hospital SSO
                  </Button>
                </div>
              )}
              {ssoChecking && (
                <div className="text-xs text-slate-500 flex items-center gap-1.5 -mt-2" data-testid="sso-checking">
                  <Loader2 className="w-3 h-3 animate-spin" />Checking SSO…
                </div>
              )}
            </form>

            <div className="mt-6">
              <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-3">{t("login.quick_access")}</div>
              <div className="grid grid-cols-3 gap-2">
                {ROLE_CHIPS.map((r) => {
                  const Icon = r.icon;
                  return (
                    <button
                      key={r.username}
                      type="button"
                      disabled={busy}
                      onClick={() => submit(r.username, r.password)}
                      data-testid={`login-role-${r.username}`}
                      className="group flex flex-col items-center justify-center gap-1.5 p-3 rounded-lg border border-slate-200 hover:border-teal-400 hover:bg-teal-50 transition-all"
                    >
                      <div className={`w-8 h-8 rounded-md bg-gradient-to-br ${r.color} grid place-items-center text-white`}>
                        <Icon className="w-4 h-4" />
                      </div>
                      <div className="text-[11px] font-medium text-slate-700 group-hover:text-teal-700">{r.label}</div>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
