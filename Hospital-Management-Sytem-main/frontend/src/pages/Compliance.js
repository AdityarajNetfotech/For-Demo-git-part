import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ShieldCheck, AlertTriangle, CheckCircle2, FileLock2 } from "lucide-react";

function ChecklistPanel({ title, subtitle, items, accent }) {
  const passes = items.filter((i) => i.status === "pass").length;
  return (
    <Card className="p-5 bg-white" data-testid={`compliance-${title.toLowerCase().replace(/\s+/g,'-')}`}>
      <div className="flex items-center justify-between mb-1">
        <div className="flex items-center gap-2">
          <ShieldCheck className={`w-4 h-4 ${accent}`} />
          <h3 className="font-outfit text-lg font-medium text-slate-900">{title}</h3>
        </div>
        <Badge variant="outline" className="bg-slate-50 text-slate-700 border-slate-200 tabular">
          {passes}/{items.length}
        </Badge>
      </div>
      <p className="text-xs text-slate-500 mb-4">{subtitle}</p>
      <div className="space-y-2">
        {items.map((it) => (
          <div key={it.id} className="flex items-center gap-3 py-1.5">
            {it.status === "pass" ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0" />
            ) : (
              <AlertTriangle className="w-4 h-4 text-amber-600 flex-shrink-0" />
            )}
            <span className="text-sm text-slate-700 flex-1">{it.label}</span>
            <Badge variant="outline" className={
              it.status === "pass" ? "bg-emerald-50 text-emerald-800 border-emerald-200" : "bg-amber-50 text-amber-900 border-amber-200"
            }>{it.status}</Badge>
          </div>
        ))}
      </div>
    </Card>
  );
}

export default function Compliance() {
  const [data, setData] = useState(null);
  useEffect(() => {
    api.get("/compliance/overview").then((r) => setData(r.data));
  }, []);
  if (!data) return <div className="text-slate-500">Loading…</div>;

  return (
    <div className="space-y-6 fade-up" data-testid="compliance-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Compliance & Audit</h1>
        <p className="text-sm text-slate-500 mt-1">HIPAA · GDPR · DPDP Act 2023 · Immutable audit log</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <ChecklistPanel title="HIPAA"     subtitle="US Health Insurance Portability & Accountability Act" items={data.hipaa} accent="text-sky-600" />
        <ChecklistPanel title="GDPR"      subtitle="EU General Data Protection Regulation"                items={data.gdpr}  accent="text-violet-600" />
        <ChecklistPanel title="DPDP Act"  subtitle="India Digital Personal Data Protection Act 2023"     items={data.dpdp}  accent="text-teal-600" />
      </div>

      <Card className="p-5 bg-white" data-testid="audit-log">
        <div className="flex items-center gap-2 mb-4">
          <FileLock2 className="w-4 h-4 text-slate-700" />
          <h3 className="font-outfit text-lg font-medium text-slate-900">Immutable Audit Log</h3>
          <Badge variant="outline" className="ml-2 bg-slate-100 text-slate-700 border-slate-200">SHA-256 chained</Badge>
        </div>
        <ol className="relative border-l border-slate-200 ml-2">
          {data.audit_log.map((l) => (
            <li key={l.id} className="ml-6 pb-5 last:pb-0">
              <span className="absolute -left-1.5 w-3 h-3 rounded-full bg-teal-500 border-2 border-white"></span>
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div>
                  <div className="text-sm font-medium text-slate-900">{l.action}</div>
                  <div className="text-xs text-slate-500 mt-0.5">by <span className="font-mono">{l.actor}</span> · {l.ts} · IP {l.ip}</div>
                </div>
                <div className="font-mono text-[11px] text-slate-500 bg-slate-50 px-2 py-1 rounded">{l.hash}</div>
              </div>
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}
