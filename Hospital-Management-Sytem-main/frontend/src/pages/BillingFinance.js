import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { DollarSign, FileText, Bot, TrendingUp } from "lucide-react";
import { useTranslation } from "react-i18next";

export default function BillingFinance() {
  const { t } = useTranslation();
  const [data, setData] = useState(null);

  useEffect(() => {
    api.get("/billing/summary").then((r) => setData(r.data));
  }, []);

  if (!data) return <div className="text-slate-500">{t("common.loading")}</div>;

  const claimBadge = (s) => s === "Approved" ? "bg-emerald-100 text-emerald-800 border-emerald-200" :
                            s === "Pending"  ? "bg-amber-100 text-amber-900 border-amber-200" :
                            s === "Pre-auth" ? "bg-sky-100 text-sky-800 border-sky-200" :
                                               "bg-rose-100 text-rose-800 border-rose-200";

  return (
    <div className="space-y-6 fade-up" data-testid="billing-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("billing.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("billing.subtitle")}</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><DollarSign className="w-3.5 h-3.5" /> {t("billing.revenue_today")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">${(data.revenue_today/1000).toFixed(1)}K</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><TrendingUp className="w-3.5 h-3.5" /> {t("billing.mtd")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">${(data.revenue_mtd/1_000_000).toFixed(2)}M</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("billing.outstanding")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-amber-700">${(data.outstanding/1000).toFixed(0)}K</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("billing.claims_approval")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-emerald-700">{data.claims_approved_pct}%</div></Card>
      </div>

      <Card className="p-5 bg-white" data-testid="revenue-chart">
        <h3 className="font-outfit text-lg font-medium text-slate-900 mb-3">{t("billing.revenue_trend")}</h3>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.revenue_trend}>
              <defs>
                <linearGradient id="rev" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#0d9488" stopOpacity={0.3} />
                  <stop offset="100%" stopColor="#0d9488" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="day" tick={{ fontSize: 12, fill: "#64748b" }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} tickFormatter={(v)=>`$${(v/1000).toFixed(0)}K`} />
              <Tooltip formatter={(v) => `$${v.toLocaleString()}`} />
              <Area type="monotone" dataKey="revenue" stroke="#0d9488" strokeWidth={2.5} fill="url(#rev)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="p-5 bg-white lg:col-span-2" data-testid="claims-table">
          <div className="flex items-center gap-2 mb-3">
            <FileText className="w-4 h-4 text-teal-600" />
            <h3 className="font-outfit text-lg font-medium text-slate-900">{t("billing.claims_title")}</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                  <th className="py-3 pr-4 font-semibold">{t("billing.col_claim")}</th>
                  <th className="py-3 pr-4 font-semibold">{t("billing.col_patient")}</th>
                  <th className="py-3 pr-4 font-semibold">{t("billing.col_tpa")}</th>
                  <th className="py-3 pr-4 font-semibold">{t("billing.col_amount")}</th>
                  <th className="py-3 pr-4 font-semibold">{t("billing.col_status")}</th>
                </tr>
              </thead>
              <tbody>
                {data.claims.map((c) => (
                  <tr key={c.id} className="border-b border-slate-100 hover:bg-slate-50">
                    <td className="py-3 pr-4 font-mono text-xs">{c.id}</td>
                    <td className="py-3 pr-4 font-medium text-slate-900">{c.patient}</td>
                    <td className="py-3 pr-4 text-slate-700">{c.tpa}</td>
                    <td className="py-3 pr-4 tabular">${c.amount.toLocaleString()}</td>
                    <td className="py-3 pr-4"><Badge variant="outline" className={claimBadge(c.status)}>{c.status}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card className="p-5 ai-card-glow text-white relative" data-testid="revenue-bot-card">
          <div className="relative">
            <div className="flex items-center gap-2 mb-3">
              <Bot className="w-4 h-4 text-teal-300" />
              <h3 className="font-outfit text-lg font-medium text-white">{t("billing.revenue_bot")}</h3>
            </div>
            <p className="text-xs text-slate-300 mb-4">{t("billing.audited_today")}</p>
            <div className="space-y-2.5">
              {data.revenue_bot_findings.map((f) => (
                <div key={f.id} className="rounded-lg p-3 border border-teal-500/20 bg-slate-800/50">
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="text-teal-300 font-semibold">{f.type}</span>
                    <span className={`tabular font-semibold ${f.impact >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      {f.impact >= 0 ? "+" : ""}${f.impact}
                    </span>
                  </div>
                  <div className="text-sm text-slate-200">{f.msg}</div>
                  <div className="text-[10px] font-mono text-slate-400 mt-1">{f.patient_uhid}</div>
                </div>
              ))}
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
