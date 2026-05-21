import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Pill, AlertTriangle, Package, DollarSign, Calendar } from "lucide-react";
import { toast } from "sonner";
import { useTranslation } from "react-i18next";

export default function Pharmacy() {
  const { t } = useTranslation();
  const [items, setItems] = useState([]);
  const [kpis, setKpis] = useState(null);

  const load = () => {
    api.get("/pharmacy/items").then((r) => setItems(r.data));
    api.get("/pharmacy/kpis").then((r) => setKpis(r.data));
  };
  useEffect(() => { load(); }, []);

  const dispense = async (id) => {
    try {
      await api.post("/pharmacy/dispense", { item_id: id, quantity: 1 });
      toast.success("Dispensed (FIFO/FEFO)");
      load();
    } catch {
      toast.error("Dispense failed");
    }
  };

  // FIFO/FEFO: sort by expiry ascending
  const sorted = [...items].sort((a,b) => a.expiry_date.localeCompare(b.expiry_date));

  const expiryBadge = (d) => {
    const days = (new Date(d) - new Date()) / (1000*60*60*24);
    if (days < 30)  return "bg-rose-100 text-rose-800 border-rose-200";
    if (days < 90)  return "bg-amber-100 text-amber-800 border-amber-200";
    return "bg-emerald-50 text-emerald-700 border-emerald-200";
  };

  return (
    <div className="space-y-6 fade-up" data-testid="pharmacy-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("pharm.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("pharm.subtitle")}</p>
      </div>

      {kpis && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><Package className="w-3.5 h-3.5" /> {t("pharm.total_skus")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">{kpis.total_skus}</div></Card>
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><AlertTriangle className="w-3.5 h-3.5" /> {t("pharm.low_stock")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-rose-700">{kpis.low_stock}</div></Card>
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><Calendar className="w-3.5 h-3.5" /> {t("pharm.near_expiry")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-amber-700">{kpis.near_expiry}</div></Card>
          <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold flex items-center gap-1.5"><DollarSign className="w-3.5 h-3.5" /> {t("pharm.stock_value")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">${(kpis.total_value/1000).toFixed(1)}K</div></Card>
        </div>
      )}

      {/* AI Procurement banner */}
      {kpis && kpis.procurement_alerts.length > 0 && (
        <Card className="p-5 bg-amber-50 border-amber-200" data-testid="procurement-alerts">
          <div className="flex items-center gap-2 mb-3">
            <AlertTriangle className="w-5 h-5 text-amber-700" />
            <h3 className="font-outfit text-lg font-semibold text-amber-900">{t("pharm.procurement_alerts")}</h3>
            <Badge className="bg-amber-700 text-white border-amber-700 hover:bg-amber-700 ml-auto">{kpis.procurement_alerts.length} {t("pharm.items")}</Badge>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {kpis.procurement_alerts.map((a, i) => (
              <div key={i} className="bg-white rounded-lg border border-amber-200 p-3" data-testid={`procurement-alert-${i}`}>
                <div className="font-medium text-slate-900 text-sm">{a.item}</div>
                <div className="text-xs text-slate-600 mt-1">{t("pharm.col_stock")}: <span className="font-semibold tabular">{a.current_stock}</span> · Reorder: {a.reorder_level}</div>
                <div className={`text-xs mt-1.5 font-semibold ${a.severity === "critical" ? "text-rose-700" : "text-amber-700"}`}>
                  {t("pharm.predicted", { days: a.predicted_stockout_days })}
                </div>
                <div className="text-xs text-slate-500 mt-0.5">{t("pharm.supplier")}: {a.supplier}</div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Stock list */}
      <Card className="p-5 bg-white">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Pill className="w-4 h-4 text-teal-600" />
            <h3 className="font-outfit text-lg font-medium text-slate-900">{t("pharm.fifo_fefo")}</h3>
          </div>
          <span className="text-xs text-slate-500">{t("pharm.sorted_by_expiry")}</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="pharmacy-table">
            <thead>
              <tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                <th className="py-3 pr-4 font-semibold">{t("pharm.col_drug")}</th>
                <th className="py-3 pr-4 font-semibold">{t("pharm.col_sku")}</th>
                <th className="py-3 pr-4 font-semibold">{t("pharm.col_category")}</th>
                <th className="py-3 pr-4 font-semibold">{t("pharm.col_stock")}</th>
                <th className="py-3 pr-4 font-semibold">{t("pharm.col_expiry")}</th>
                <th className="py-3 pr-4 font-semibold">{t("pharm.col_price")}</th>
                <th className="py-3 pr-4 font-semibold">{t("pharm.col_action")}</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((it) => (
                <tr key={it.id} className="border-b border-slate-100 hover:bg-slate-50 transition-colors" data-testid={`pharmacy-row-${it.sku}`}>
                  <td className="py-3 pr-4 font-medium text-slate-900">{it.name}</td>
                  <td className="py-3 pr-4">
                    <div className="font-mono text-xs text-slate-700">{it.sku}</div>
                    <div className="font-mono text-[11px] text-slate-500">{it.batch_no}</div>
                  </td>
                  <td className="py-3 pr-4 text-slate-700">{it.category}</td>
                  <td className="py-3 pr-4">
                    <span className={`tabular font-semibold ${it.stock <= it.reorder_level ? "text-rose-700" : "text-slate-900"}`}>{it.stock}</span>
                    <span className="text-xs text-slate-500"> / {it.reorder_level}</span>
                  </td>
                  <td className="py-3 pr-4">
                    <Badge variant="outline" className={expiryBadge(it.expiry_date)}>{it.expiry_date}</Badge>
                  </td>
                  <td className="py-3 pr-4 tabular">${it.unit_price.toFixed(2)}</td>
                  <td className="py-3 pr-4">
                    <Button size="sm" variant="outline" onClick={() => dispense(it.id)} data-testid={`dispense-${it.sku}`}>{t("pharm.dispense")}</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
