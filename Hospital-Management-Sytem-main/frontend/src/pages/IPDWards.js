import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { BedDouble } from "lucide-react";
import { useTranslation } from "react-i18next";

const STATUS_CLASS = {
  occupied: "bed-occupied",
  available: "bed-available",
  reserved: "bed-reserved",
  maintenance: "bed-maintenance",
};

const STATUS_DOT = {
  occupied: "bg-sky-500",
  available: "bg-emerald-500",
  reserved: "bg-amber-500",
  maintenance: "bg-slate-400",
};

export default function IPDWards() {
  const { t } = useTranslation();
  const [data, setData] = useState(null);

  useEffect(() => {
    api.get("/ipd/beds").then((r) => setData(r.data));
  }, []);

  if (!data) return <div className="text-slate-500">{t("ipd.loading")}</div>;

  return (
    <div className="space-y-6 fade-up" data-testid="ipd-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("ipd.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("ipd.subtitle")}</p>
      </div>

      {/* Legend */}
      <div className="flex flex-wrap gap-3">
        {[
          {s:"occupied", l:t("ipd.occupied")},
          {s:"available", l:t("ipd.available")},
          {s:"reserved", l:t("ipd.reserved")},
          {s:"maintenance", l:t("ipd.maintenance")},
        ].map((x) => (
          <div key={x.s} className="flex items-center gap-2 text-sm text-slate-600">
            <span className={`w-2.5 h-2.5 rounded-full ${STATUS_DOT[x.s]}`}></span>{x.l}
          </div>
        ))}
      </div>

      {data.wards.map((w) => {
        const stats = w.beds.reduce((acc, b) => ({...acc, [b.status]: (acc[b.status]||0)+1}), {});
        return (
          <Card key={w.name} className="p-6 bg-white" data-testid={`ward-${w.name.replace(/\s+/g,'-').toLowerCase()}`}>
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <BedDouble className="w-4 h-4 text-teal-600" />
                <h3 className="font-outfit text-lg font-medium text-slate-900">{w.name}</h3>
              </div>
              <div className="flex gap-2 text-xs">
                <Badge variant="outline" className="bg-sky-50 text-sky-700 border-sky-200">{stats.occupied||0} {t("ipd.occ_short")}</Badge>
                <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200">{stats.available||0} {t("ipd.avail_short")}</Badge>
                <Badge variant="outline" className="bg-amber-50 text-amber-800 border-amber-200">{stats.reserved||0} {t("ipd.reserved_short")}</Badge>
                <Badge variant="outline" className="bg-slate-100 text-slate-700 border-slate-200">{stats.maintenance||0} {t("ipd.maint_short")}</Badge>
              </div>
            </div>
            <div className="grid grid-cols-4 sm:grid-cols-6 md:grid-cols-8 gap-2.5">
              {w.beds.map((b) => (
                <div
                  key={b.id}
                  data-testid={`bed-${b.id}`}
                  className={`${STATUS_CLASS[b.status]} rounded-lg p-2.5 text-center transition-transform hover:-translate-y-0.5`}
                >
                  <div className="font-mono text-xs font-semibold">{b.id}</div>
                  <div className="text-[10px] mt-0.5 truncate">{b.patient_uhid || "—"}</div>
                </div>
              ))}
            </div>
          </Card>
        );
      })}

      {/* Discharge pipeline */}
      <Card className="p-6 bg-white" data-testid="discharge-pipeline">
        <h3 className="font-outfit text-lg font-medium text-slate-900 mb-4">{t("ipd.discharge_pipeline")}</h3>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {data.discharge_pipeline.map((col) => (
            <div key={col.stage} className="bg-slate-50 rounded-lg p-3">
              <div className="text-xs uppercase tracking-widest text-slate-600 font-semibold mb-2">{col.stage}</div>
              <div className="space-y-2">
                {col.patients.map((p) => (
                  <div key={p.uhid} className="bg-white border border-slate-200 rounded-md p-2.5 text-sm">
                    <div className="font-medium text-slate-900">{p.name}</div>
                    <div className="font-mono text-[11px] text-slate-500 mt-0.5">{p.uhid}</div>
                    <div className="text-xs text-slate-600 mt-1">{p.doctor}</div>
                  </div>
                ))}
                {col.patients.length === 0 && <div className="text-xs text-slate-400">{t("ipd.no_patients")}</div>}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
