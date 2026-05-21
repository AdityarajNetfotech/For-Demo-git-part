import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { DollarSign, Check } from "lucide-react";

export default function BillingPlans() {
  const [plans, setPlans] = useState([]);
  const [summary, setSummary] = useState(null);

  useEffect(() => {
    api.get("/plans").then((r) => setPlans(r.data.plans));
    api.get("/plans/summary").then((r) => setSummary(r.data)).catch(()=>{});
  }, []);

  return (
    <div className="space-y-6 fade-up" data-testid="billing-plans-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Subscription Plans</h1>
        <p className="text-sm text-slate-500 mt-1">Network-wide MRR · ARR · plan distribution</p>
      </div>

      {summary && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><DollarSign className="w-3.5 h-3.5" /> MRR</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">${summary.mrr.toLocaleString()}</div></Card>
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">ARR</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">${(summary.arr/1000).toFixed(1)}K</div></Card>
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Trial</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-sky-700">{summary.trial_active}</div></Card>
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Overdue</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-rose-700">{summary.overdue}</div></Card>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        {plans.map((p) => (
          <Card key={p.id} className={`p-6 ${p.id === "professional" ? "border-2 border-teal-500 relative" : ""}`} data-testid={`plan-${p.id}`}>
            {p.id === "professional" && <Badge className="absolute -top-3 left-6 bg-teal-700 text-white border-teal-700 hover:bg-teal-700">Most Popular</Badge>}
            <div className="font-outfit text-2xl font-semibold tracking-tight">{p.name}</div>
            <div className="mt-3"><span className="font-outfit text-4xl font-bold">${p.price}</span><span className="text-sm text-slate-500">/mo</span></div>
            <ul className="mt-5 space-y-2 text-sm text-slate-700">
              <li className="flex items-center gap-2"><Check className="w-4 h-4 text-emerald-600" /> Up to {p.beds_max.toLocaleString()} beds</li>
              <li className="flex items-center gap-2"><Check className="w-4 h-4 text-emerald-600" /> {p.users_max.toLocaleString()} users</li>
              <li className="flex items-center gap-2"><Check className="w-4 h-4 text-emerald-600" /> {p.ai_agents} AI agents</li>
              <li className="flex items-center gap-2"><Check className="w-4 h-4 text-emerald-600" /> {p.support} support</li>
            </ul>
            {summary && summary.by_plan[p.name] !== undefined && (
              <div className="mt-5 pt-4 border-t border-slate-200 text-xs text-slate-500">
                <span className="font-semibold tabular text-slate-900">{summary.by_plan[p.name] || 0}</span> hospitals on this plan
              </div>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}
