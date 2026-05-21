import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Checkbox } from "@/components/ui/checkbox";
import { Scissors, ClipboardCheck, Package } from "lucide-react";
import { useTranslation } from "react-i18next";

export default function OperationTheater() {
  const { t } = useTranslation();
  const [data, setData] = useState(null);

  useEffect(() => {
    api.get("/ot/status").then((r) => setData(r.data));
  }, []);

  if (!data) return <div className="text-slate-500">{t("ot.loading")}</div>;

  return (
    <div className="space-y-6 fade-up" data-testid="ot-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("ot.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("ot.subtitle")}</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {data.ots.map((ot) => {
          const totalChecklist = ot.checklist.reduce((a,p)=>a+p.items.length, 0);
          const doneChecklist = ot.checklist.reduce((a,p)=>a+p.items.filter(i=>i.done).length, 0);
          const pct = Math.round((doneChecklist/totalChecklist)*100);
          return (
            <Card key={ot.id} className="p-5 bg-white" data-testid={`ot-card-${ot.id}`}>
              <div className="flex items-start justify-between mb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <Scissors className="w-4 h-4 text-teal-600" />
                    <span className="font-outfit text-lg font-semibold text-slate-900">{ot.id}</span>
                    <Badge variant="outline" className={
                      ot.status === "In Surgery" ? "bg-rose-50 text-rose-700 border-rose-200" :
                      ot.status === "Cleaning"   ? "bg-amber-50 text-amber-800 border-amber-200" :
                      ot.status === "Available"  ? "bg-emerald-50 text-emerald-700 border-emerald-200" :
                      "bg-sky-50 text-sky-700 border-sky-200"
                    }>{ot.status}</Badge>
                  </div>
                  <div className="text-sm text-slate-700 mt-2">{ot.procedure}</div>
                  <div className="text-xs text-slate-500 mt-0.5">{ot.surgeon} · <span className="font-mono">{ot.patient_uhid}</span> · {ot.start_time}–{ot.end_time}</div>
                </div>
                {ot.status === "In Surgery" && (
                  <div className="text-right">
                    <div className="text-xs text-slate-500">{t("ot.progress")}</div>
                    <div className="font-outfit text-2xl font-semibold text-slate-900 tabular">{ot.progress}%</div>
                  </div>
                )}
              </div>
              {ot.status === "In Surgery" && <Progress value={ot.progress} className="h-1.5 mb-4" />}

              {/* Checklist */}
              <div className="mt-2">
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-1.5 text-sm font-medium text-slate-700">
                    <ClipboardCheck className="w-4 h-4" /> {t("ot.who_checklist")}
                  </div>
                  <Badge className={pct === 100 ? "bg-emerald-100 text-emerald-800 border-emerald-200" : "bg-amber-100 text-amber-800 border-amber-200"} variant="outline">{doneChecklist}/{totalChecklist} · {pct}%</Badge>
                </div>
                <div className="space-y-3">
                  {ot.checklist.map((phase) => (
                    <div key={phase.phase}>
                      <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-1.5">{phase.phase}</div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                        {phase.items.map((it) => (
                          <label key={it.label} className="flex items-center gap-2 text-sm">
                            <Checkbox checked={it.done} className="data-[state=checked]:bg-teal-600 data-[state=checked]:border-teal-600" />
                            <span className={it.done ? "text-slate-700" : "text-slate-500"}>{it.label}</span>
                          </label>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Consumables */}
              <div className="mt-4 pt-4 border-t border-slate-200">
                <div className="flex items-center gap-1.5 text-sm font-medium text-slate-700 mb-2">
                  <Package className="w-4 h-4" /> {t("ot.consumables")}
                </div>
                <div className="grid grid-cols-3 gap-2">
                  {ot.consumables.map((c) => (
                    <div key={c.name} className="bg-slate-50 rounded-md p-2">
                      <div className="text-xs text-slate-600">{c.name}</div>
                      <div className="font-outfit font-semibold text-slate-900 tabular">{c.remaining}</div>
                      <div className="text-[10px] text-slate-500">{t("ot.used")} {c.used}</div>
                    </div>
                  ))}
                </div>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
