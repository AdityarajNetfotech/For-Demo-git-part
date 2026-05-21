import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/auth/AuthContext";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { LineChart, Line, AreaChart, Area, ResponsiveContainer, XAxis, YAxis, Tooltip } from "recharts";
import { Users, BedDouble, DollarSign, AlertTriangle, Activity, Stethoscope, HeartPulse, Scissors, ClipboardList, Calendar, FileSignature } from "lucide-react";

function KPI({ icon: Icon, label, value, sub, accent = "teal", testId }) {
  const colorMap = {
    teal: "bg-teal-50 text-teal-700",
    sky: "bg-sky-50 text-sky-700",
    amber: "bg-amber-50 text-amber-700",
    rose: "bg-rose-50 text-rose-700",
  };
  return (
    <Card className="p-5 bg-white border border-slate-200 hover:shadow-md transition-shadow" data-testid={testId}>
      <div className="flex items-start justify-between">
        <div>
          <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{label}</div>
          <div className="font-outfit text-3xl font-semibold text-slate-900 mt-1.5 tabular">{value}</div>
          {sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}
        </div>
        <div className={`w-10 h-10 rounded-lg grid place-items-center ${colorMap[accent]}`}>
          <Icon className="w-5 h-5" />
        </div>
      </div>
    </Card>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [doctorKpi, setDoctorKpi] = useState(null);
  const [liveAlerts, setLiveAlerts] = useState([]);

  useEffect(() => {
    const fetchKpis = () => api.get("/dashboard/kpis").then((r) => setData(r.data)).catch(() => { /* silent — role may not have access */ });
    fetchKpis();
    const t = setInterval(fetchKpis, 15000);

    // Doctor-specific personal dashboard (only for doctor role)
    if (user?.role === "doctor") {
      const fetchDoc = () => api.get("/doctor/dashboard").then((r) => setDoctorKpi(r.data)).catch(() => {});
      fetchDoc();
    }

    const refetchOnHospitalChange = () => {
      setLiveAlerts([]);
      fetchKpis();
    };
    window.addEventListener("hms:hospital-changed", refetchOnHospitalChange);

    // WebSocket connection for real-time alerts (re-connects when hospital changes)
    let ws;
    let reconnectTimer;
    let manualClose = false;
    const connect = () => {
      const token = localStorage.getItem("hms_token");
      const hid = localStorage.getItem("hms_hospital_id") || "";
      const wsUrl = process.env.REACT_APP_BACKEND_URL.replace(/^http/, "ws") +
        `/api/ws/alerts?token=${token}` + (hid ? `&hospital_id=${encodeURIComponent(hid)}` : "");
      try {
        ws = new WebSocket(wsUrl);
        ws.onmessage = (e) => {
          try {
            const a = JSON.parse(e.data);
            setLiveAlerts((prev) => {
              // Deduplicate by id so reconnects (welcome alert) and duplicate broadcasts
              // don't trigger React's "two children with the same key" warning.
              const filtered = prev.filter((x) => (x.id || "") !== (a.id || ""));
              return [a, ...filtered].slice(0, 8);
            });
          } catch { /* ignore */ }
        };
        ws.onclose = () => {
          if (!manualClose) reconnectTimer = setTimeout(connect, 3000);
        };
      } catch { /* ignore */ }
    };
    connect();

    const reconnectOnHospitalChange = () => {
      manualClose = true;
      if (ws) ws.close();
      manualClose = false;
      setTimeout(connect, 200);
    };
    window.addEventListener("hms:hospital-changed", reconnectOnHospitalChange);

    return () => {
      clearInterval(t);
      window.removeEventListener("hms:hospital-changed", refetchOnHospitalChange);
      window.removeEventListener("hms:hospital-changed", reconnectOnHospitalChange);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      manualClose = true;
      if (ws) { ws.onclose = null; ws.close(); }
    };
  }, []);

  if (!data) return <div className="text-slate-500">Loading dashboard…</div>;

  // Merge live alerts with seeded; live appear first
  const mergedAlerts = [...liveAlerts, ...data.alerts].slice(0, 10);

  const sparkData = data.daily_admissions.map((v, i) => ({ d: i, v }));

  return (
    <div className="space-y-6 fade-up" data-testid="dashboard-page">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">
            {user?.role === "doctor" ? `Welcome, ${user.name}` : "Operations Dashboard"}
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            {user?.role === "doctor" ? "Your personal clinical overview" : "Real-time hospital intelligence"}
          </p>
        </div>
        <div className="text-xs text-slate-500">Auto-refresh 15s</div>
      </div>

      {/* Doctor-specific personal KPIs */}
      {user?.role === "doctor" && doctorKpi && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4" data-testid="doctor-kpi-row">
          <KPI icon={Users}         label="Today's Patients"   value={doctorKpi.today_patients}    sub="OPD visits today"        accent="teal"  testId="kpi-today-patients" />
          <KPI icon={ClipboardList} label="Completed Consults" value={doctorKpi.completed_consults} sub="signed & closed today"  accent="sky"   testId="kpi-completed" />
          <KPI icon={Stethoscope}   label="Queue Size"         value={doctorKpi.queue_size}        sub="waiting / in-consult"   accent="amber" testId="kpi-queue" />
          <KPI icon={FileSignature} label="Pending SOAP"       value={doctorKpi.pending_soap}      sub="awaiting your sign-off" accent="rose"  testId="kpi-pending-soap" />
          <KPI icon={Calendar}      label="Today's Appts"      value={doctorKpi.today_appointments} sub="scheduled visits"      accent="teal"  testId="kpi-today-appts" />
        </div>
      )}

      {/* KPI row */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <KPI icon={Users}        label="Total Patients" value={data.total_patients} sub={`${data.admitted} currently admitted`} accent="teal"  testId="kpi-patients" />
        <KPI icon={BedDouble}    label="Bed Occupancy"  value={`${data.occupancy_pct}%`} sub="48 of 64 beds in use" accent="sky" testId="kpi-occupancy" />
        <KPI icon={DollarSign}   label="Revenue Today"  value={`$${(data.revenue_today/1000).toFixed(1)}K`} sub={`MTD $${(data.revenue_mtd/1_000_000).toFixed(2)}M`} accent="amber" testId="kpi-revenue" />
        <KPI icon={AlertTriangle}label="Active Alerts"  value={data.alerts.length} sub="2 critical, 2 warning" accent="rose" testId="kpi-alerts" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Department load */}
        <Card className="lg:col-span-2 p-6 bg-white" data-testid="department-load-card">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="font-outfit text-lg font-medium text-slate-900">Department Load</h3>
              <p className="text-xs text-slate-500 mt-0.5">Current capacity utilization</p>
            </div>
            <Activity className="w-4 h-4 text-slate-400" />
          </div>
          <div className="space-y-4">
            {data.departments.map((d) => (
              <div key={d.name}>
                <div className="flex items-center justify-between text-sm mb-1.5">
                  <span className="text-slate-700 font-medium">{d.name}</span>
                  <span className="text-slate-500 tabular">{d.patients} patients · {d.load}%</span>
                </div>
                <Progress value={d.load} className="h-2" />
              </div>
            ))}
          </div>
        </Card>

        {/* Daily admissions sparkline */}
        <Card className="p-6 bg-white" data-testid="admissions-spark-card">
          <h3 className="font-outfit text-lg font-medium text-slate-900">Daily Admissions</h3>
          <p className="text-xs text-slate-500 mt-0.5">Past 14 days</p>
          <div className="text-3xl font-outfit font-semibold text-slate-900 mt-3 tabular">
            {data.daily_admissions.reduce((a,b)=>a+b,0)}
            <span className="text-sm font-normal text-emerald-600 ml-2">+12.4%</span>
          </div>
          <div className="h-28 mt-3">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={sparkData}>
                <defs>
                  <linearGradient id="g1" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#14b8a6" stopOpacity={0.4} />
                    <stop offset="100%" stopColor="#14b8a6" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <Area type="monotone" dataKey="v" stroke="#0d9488" strokeWidth={2} fill="url(#g1)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* OT timeline */}
        <Card className="p-6 bg-white" data-testid="ot-timeline-card">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Scissors className="w-4 h-4 text-teal-600" />
              <h3 className="font-outfit text-lg font-medium text-slate-900">OT Timeline</h3>
            </div>
            <Badge className="bg-emerald-100 text-emerald-800 border-emerald-200 hover:bg-emerald-100">4 rooms live</Badge>
          </div>
          <div className="space-y-3">
            {data.ot_timeline.map((ot) => (
              <div key={ot.ot} className="border border-slate-200 rounded-lg p-3">
                <div className="flex items-center justify-between mb-1.5">
                  <div className="flex items-center gap-2">
                    <span className="font-outfit font-medium text-slate-900">{ot.ot}</span>
                    <Badge variant="outline" className={
                      ot.status === "In Surgery" ? "bg-rose-50 text-rose-700 border-rose-200" :
                      ot.status === "Cleaning" ? "bg-amber-50 text-amber-800 border-amber-200" :
                      "bg-sky-50 text-sky-700 border-sky-200"
                    }>{ot.status}</Badge>
                  </div>
                  <span className="text-xs text-slate-500 tabular">{ot.time}</span>
                </div>
                <div className="text-sm text-slate-700">{ot.procedure} · <span className="text-slate-500">{ot.surgeon}</span></div>
                {ot.progress > 0 && <Progress value={ot.progress} className="h-1.5 mt-2" />}
              </div>
            ))}
          </div>
        </Card>

        {/* Real-time alerts */}
        <Card className="p-6 bg-white" data-testid="alerts-card">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-600" />
              <h3 className="font-outfit text-lg font-medium text-slate-900">Real-time Alerts</h3>
              {liveAlerts.length > 0 && (
                <Badge className="bg-teal-100 text-teal-800 border-teal-200 hover:bg-teal-100" variant="outline">
                  <span className="w-1.5 h-1.5 rounded-full bg-teal-500 mr-1.5 live-dot" />WS · {liveAlerts.length} new
                </Badge>
              )}
            </div>
            <span className="text-xs text-slate-500">Last 1 hour</span>
          </div>
          <div className="space-y-2.5">
            {mergedAlerts.map((a, idx) => (
              <div
                key={a.id || idx}
                className={`flex items-start gap-3 p-3 rounded-lg border transition-colors ${
                  liveAlerts.some(la => la.id === a.id) ? "border-teal-300 bg-teal-50/50" : "border-slate-200 hover:bg-slate-50"
                }`}
                data-testid={`alert-item-${idx}`}
              >
                <div className={`w-2 h-2 rounded-full mt-1.5 ${
                  a.level === "critical" ? "bg-rose-500" : a.level === "warning" ? "bg-amber-500" : "bg-sky-500"
                }`} />
                <div className="flex-1">
                  <div className="text-sm text-slate-800">{a.msg}</div>
                  <div className="text-xs text-slate-500 mt-0.5">{a.time}</div>
                </div>
                <Badge variant="outline" className={
                  a.level === "critical" ? "bg-rose-600 text-white border-rose-600 hover:bg-rose-600" :
                  a.level === "warning"  ? "bg-amber-100 text-amber-900 border-amber-200" :
                  "bg-sky-50 text-sky-700 border-sky-200"
                }>{a.level}</Badge>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
