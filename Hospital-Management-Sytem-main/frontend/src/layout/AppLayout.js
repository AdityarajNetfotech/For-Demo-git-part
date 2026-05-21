import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { useHospital } from "@/context/HospitalContext";
import {
  LayoutDashboard, Users, Stethoscope, BedDouble, Scissors, FlaskConical,
  Pill, DollarSign, Bot, ShieldCheck, LogOut, HeartPulse, Bell, Building2,
  Activity, Sparkles, UserCog, Calendar,
  HeartHandshake, ScanLine, ListChecks, Shield, Microscope, FileSignature, Globe, Clock, Webhook, KeyRound, Heart, Inbox
} from "lucide-react";
import i18n, { LANGUAGES } from "@/i18n";
import { useTranslation } from "react-i18next";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const ALL_NAV = [
  { to: "/dashboard",      label: "Dashboard",         icon: LayoutDashboard, roles: ["super_admin","hospital_admin","doctor","nurse","receptionist","pharmacist","insurance","lab_tech"] },
  // Super Admin
  { to: "/network",        label: "Hospital Network",  icon: Building2,       roles: ["super_admin"] },
  { to: "/system-health",  label: "System Health",     icon: Activity,        roles: ["super_admin","hospital_admin"] },
  { to: "/plans",          label: "Subscription Plans",icon: Sparkles,        roles: ["super_admin"] },
  { to: "/staff",          label: "Staff Management",  icon: UserCog,         roles: ["super_admin","hospital_admin"] },
  // Patients & clinical
  { to: "/patients",       label: "Patient Registry",  icon: Users,           roles: ["super_admin","hospital_admin","doctor","nurse","receptionist","insurance"] },
  { to: "/my-patients",    label: "My Patients",       icon: HeartHandshake,  roles: ["doctor"] },
  { to: "/portal",         label: "My Health Portal",  icon: HeartPulse,      roles: ["patient"] },
  { to: "/appointments",   label: "Appointments",      icon: Calendar,        roles: ["super_admin","hospital_admin","doctor","receptionist","patient"] },
  { to: "/opd",            label: "OPD Workbench",     icon: Stethoscope,     roles: ["super_admin","hospital_admin","doctor","nurse","receptionist"] },
  { to: "/soap-review",    label: "SOAP Review",       icon: FileSignature,   roles: ["doctor","hospital_admin","super_admin"] },
  { to: "/lab-tracking",   label: "Lab Order Tracking",icon: ListChecks,      roles: ["doctor","hospital_admin","super_admin"] },
  { to: "/ipd",            label: "IPD / Wards",       icon: BedDouble,       roles: ["super_admin","hospital_admin","doctor","nurse","receptionist"] },
  { to: "/ot",             label: "Operation Theater", icon: Scissors,        roles: ["super_admin","hospital_admin","doctor","nurse"] },
  // Nurse
  { to: "/mar",            label: "MAR — Meds",        icon: ListChecks,      roles: ["nurse","hospital_admin","super_admin"] },
  { to: "/vitals",         label: "Vitals Entry",      icon: HeartPulse,      roles: ["nurse","doctor","hospital_admin","super_admin"] },
  // Lab
  { to: "/lab",            label: "Lab & Radiology",   icon: FlaskConical,    roles: ["super_admin","hospital_admin","doctor","lab_tech","nurse"] },
  { to: "/lab-entry",      label: "Result Entry",      icon: Microscope,      roles: ["lab_tech","hospital_admin","super_admin"] },
  // Pharmacy
  { to: "/rx-queue",       label: "Pending Rx",        icon: ScanLine,        roles: ["pharmacist","hospital_admin","super_admin"] },
  { to: "/pharmacy",       label: "Inventory",         icon: Pill,            roles: ["super_admin","hospital_admin","pharmacist","doctor","nurse"] },
  // Billing
  { to: "/billing",        label: "Billing & Finance", icon: DollarSign,      roles: ["super_admin","hospital_admin","insurance","receptionist"] },
  { to: "/claims",         label: "Claims",            icon: Shield,          roles: ["insurance","hospital_admin","super_admin"] },
  // AI / Compliance
  { to: "/ai-agents",      label: "AI Agent Center",   icon: Bot,             roles: ["super_admin","hospital_admin","doctor"] },
  { to: "/compliance",     label: "Compliance",        icon: ShieldCheck,     roles: ["super_admin","hospital_admin","compliance_officer"] },
  { to: "/sla",            label: "SLA Dashboard",     icon: Clock,           roles: ["compliance_officer","super_admin","hospital_admin"] },
  { to: "/attestation",    label: "Chain Attestation", icon: Shield,          roles: ["compliance_officer","super_admin","hospital_admin"] },
  { to: "/webhooks",       label: "FHIR Webhooks",     icon: Webhook,         roles: ["super_admin","hospital_admin"] },
  { to: "/admin/sso",      label: "Single Sign-On",    icon: KeyRound,        roles: ["super_admin","hospital_admin"] },
  { to: "/admin/abdm",     label: "ABDM Integration",  icon: Heart,           roles: ["super_admin","hospital_admin"] },
  { to: "/admin/abdm/consents", label: "ABDM Consents",icon: Inbox,           roles: ["super_admin","hospital_admin","compliance_officer"] },
];

const ROLE_LABELS = {
  super_admin: "Super Admin", hospital_admin: "Hospital Admin", doctor: "Doctor",
  compliance_officer: "Compliance Officer",
  nurse: "Nurse", patient: "Patient", receptionist: "Receptionist",
  pharmacist: "Pharmacist", insurance: "Insurance", lab_tech: "Lab Tech",
};

export default function AppLayout() {
  const { user, logout } = useAuth();
  const { hospitals, current, setCurrent } = useHospital();
  const nav = useNavigate();
  const { t } = useTranslation();
  const [lang, setLang] = useState(i18n.language || "en");

  // Map nav `label` → i18n key
  const NAV_LABEL_MAP = {
    "Dashboard": "nav.dashboard", "Patient Registry": "nav.patients",
    "OPD Workbench": "nav.opd", "SOAP Review": "nav.soap_review",
    "Lab Order Tracking": "nav.lab_tracking", "IPD / Wards": "nav.ipd",
    "Operation Theater": "nav.ot", "Lab & Radiology": "nav.lab",
    "Result Entry": "nav.lab_entry", "Inventory": "nav.pharmacy",
    "Pending Rx": "nav.rx_queue", "MAR — Meds": "nav.mar",
    "Billing & Finance": "nav.billing", "AI Agent Center": "nav.ai_agents",
    "Compliance": "nav.compliance", "Chain Attestation": "nav.attestation",
    "SLA Dashboard": "nav.sla", "FHIR Webhooks": "nav.webhooks", "Single Sign-On": "nav.sso",
    "Staff Management": "nav.staff", "Appointments": "nav.appointments",
    "My Health Portal": "nav.portal",
  };

  const allowed = ALL_NAV.filter((n) => n.roles === "*" || n.roles.includes(user.role));
  const initials = (user.name || user.username).split(" ").map((s) => s[0]).join("").slice(0, 2).toUpperCase();

  return (
    <div className="min-h-screen flex bg-slate-50">
      {/* Sidebar */}
      <aside className="w-64 bg-slate-900 text-slate-300 flex flex-col fixed inset-y-0 left-0" data-testid="app-sidebar">
        <div className="px-5 py-5 border-b border-slate-800 flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-lg bg-teal-500 grid place-items-center text-white">
            <HeartPulse className="w-5 h-5" />
          </div>
          <div>
            <div className="font-outfit text-lg font-semibold text-white tracking-tight">Meridian</div>
            <div className="text-[10px] uppercase tracking-widest text-slate-500">Hospital OS</div>
          </div>
        </div>

        <nav className="flex-1 py-3 overflow-y-auto">
          {allowed.map((n) => {
            const Icon = n.icon;
            return (
              <NavLink
                key={n.to}
                to={n.to}
                data-testid={`nav-${n.to.slice(1)}`}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-5 py-2.5 text-sm transition-colors ${
                    isActive
                      ? "bg-teal-500/10 text-teal-300 border-r-2 border-teal-500"
                      : "hover:bg-slate-800 hover:text-white"
                  }`
                }
              >
                <Icon className="w-4 h-4" />
                <span>{NAV_LABEL_MAP[n.label] ? t(NAV_LABEL_MAP[n.label]) : n.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="px-4 py-3 border-t border-slate-800">
          <div className="flex items-center gap-3">
            <Avatar className="w-9 h-9 bg-teal-700">
              <AvatarFallback className="bg-teal-700 text-white text-xs font-semibold">{initials}</AvatarFallback>
            </Avatar>
            <div className="flex-1 min-w-0">
              <div className="text-sm font-medium text-white truncate">{user.name}</div>
              <div className="text-[11px] text-slate-400">{ROLE_LABELS[user.role]}</div>
            </div>
            <Button
              size="icon"
              variant="ghost"
              onClick={async () => { await logout(); nav("/login"); }}
              data-testid="logout-btn"
              className="text-slate-400 hover:text-white hover:bg-slate-800 h-8 w-8"
            >
              <LogOut className="w-4 h-4" />
            </Button>
          </div>
        </div>
      </aside>

      {/* Main */}
      <main className="flex-1 ml-64">
        {/* Top bar */}
        <header className="h-14 bg-white border-b border-slate-200 flex items-center justify-between px-6 sticky top-0 z-30">
          <div className="flex items-center gap-3">
            <Badge className="bg-emerald-100 text-emerald-800 border-emerald-200 hover:bg-emerald-100">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 mr-1.5 live-dot" /> Live
            </Badge>
            {hospitals.length > 0 && current ? (
              <Select value={current.id} onValueChange={(id) => {
                const h = hospitals.find((x) => x.id === id);
                if (h) setCurrent(h);
              }}>
                <SelectTrigger className="h-8 text-sm border-slate-200 w-64" data-testid="hospital-switcher">
                  <Building2 className="w-3.5 h-3.5 text-teal-600" />
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {hospitals.map((h) => (
                    <SelectItem key={h.id} value={h.id} data-testid={`hospital-option-${h.id}`}>
                      <div>
                        <div className="font-medium">{h.name}</div>
                        <div className="text-xs text-slate-500">{h.city} · {h.beds} beds</div>
                      </div>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            ) : (
              <span className="text-sm text-slate-500">St. Meridian General · Bengaluru</span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Select value={lang} onValueChange={(v) => { setLang(v); i18n.changeLanguage(v); localStorage.setItem("hms_lang", v); }}>
              <SelectTrigger className="h-8 text-xs border-slate-200 w-28" data-testid="lang-switcher">
                <Globe className="w-3.5 h-3.5 text-slate-500" />
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {LANGUAGES.map((l) => (
                  <SelectItem key={l.code} value={l.code} data-testid={`lang-${l.code}`}>{l.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button variant="ghost" size="icon" data-testid="notifications-btn">
              <Bell className="w-4 h-4" />
            </Button>
          </div>
        </header>

        <div className="p-6 max-w-[1600px] mx-auto">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
