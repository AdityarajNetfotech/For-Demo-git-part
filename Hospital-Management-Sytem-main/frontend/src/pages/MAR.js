import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Pill, ScanLine, Check, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import { useTranslation } from "react-i18next";

export default function MAR() {
  const { t } = useTranslation();
  const [rows, setRows] = useState([]);
  const [scanFor, setScanFor] = useState(null);
  const [code, setCode] = useState("");

  const load = () => api.get("/mar").then((r) => setRows(r.data));
  useEffect(() => { load(); }, []);

  const administer = async () => {
    if (!scanFor) return;
    try {
      await api.post("/mar/administer", { slot_id: scanFor.slot_id, barcode_scanned: code.trim() });
      toast.success(`✓ ${scanFor.drug} administered`);
      setScanFor(null); setCode("");
      load();
    } catch (e) { toast.error(e.response?.data?.detail || "Barcode mismatch"); }
  };

  const pending = rows.filter((r) => r.status === "Pending").length;
  const done = rows.filter((r) => r.status === "Administered").length;

  return (
    <div className="space-y-6 fade-up" data-testid="mar-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{t("mar.title")}</h1>
        <p className="text-sm text-slate-500 mt-1">{t("mar.subtitle")}</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("mar.pending")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-rose-700">{pending}</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("mar.administered_today")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular text-emerald-700">{done}</div></Card>
        <Card className="p-5"><div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">{t("mar.total_slots")}</div><div className="font-outfit text-3xl font-semibold mt-1 tabular">{rows.length}</div></Card>
      </div>

      <Card className="p-5 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="mar-table">
            <thead><tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
              <th className="py-3 pr-4 font-semibold">{t("mar.col_time")}</th><th className="py-3 pr-4 font-semibold">{t("mar.col_patient")}</th><th className="py-3 pr-4 font-semibold">{t("mar.col_drug")}</th><th className="py-3 pr-4 font-semibold">{t("mar.col_dose")}</th><th className="py-3 pr-4 font-semibold">{t("mar.col_status")}</th><th className="py-3 pr-4 font-semibold">{t("mar.col_action")}</th>
            </tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.slot_id} className="border-b border-slate-100 hover:bg-slate-50" data-testid={`mar-row-${r.slot_id}`}>
                <td className="py-3 pr-4 font-mono text-xs tabular">{r.scheduled_at}</td>
                <td className="py-3 pr-4 font-mono text-xs">{r.patient_uhid}</td>
                <td className="py-3 pr-4 font-medium text-slate-900 inline-flex items-center gap-1.5"><Pill className="w-3.5 h-3.5 text-teal-600" />{r.drug}</td>
                <td className="py-3 pr-4 tabular">{r.dose}</td>
                <td className="py-3 pr-4">
                  {r.status === "Administered" ? (
                    <Badge variant="outline" className="bg-emerald-50 text-emerald-800 border-emerald-200"><Check className="w-3 h-3 mr-1" />{t("mar.administered")}</Badge>
                  ) : (
                    <Badge variant="outline" className="bg-amber-50 text-amber-900 border-amber-200">{t("mar.pending")}</Badge>
                  )}
                </td>
                <td className="py-3 pr-4">
                  {r.status === "Pending" ? (
                    <Button size="sm" onClick={()=>{setScanFor(r); setCode("");}} className="bg-slate-900 hover:bg-slate-800 text-white" data-testid={`scan-${r.slot_id}`}>
                      <ScanLine className="w-3.5 h-3.5 mr-1.5" />{t("mar.scan_administer")}
                    </Button>
                  ) : <span className="text-xs text-slate-500">{t("mar.by")} {r.administered_by}</span>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </Card>

      {scanFor && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm grid place-items-center z-50" data-testid="scan-modal">
          <Card className="p-6 max-w-md w-full mx-4">
            <div className="flex items-center gap-2 mb-3"><ScanLine className="w-5 h-5 text-teal-600" /><h3 className="font-outfit text-lg font-medium">{t("mar.barcode_verification")}</h3></div>
            <div className="bg-slate-50 rounded p-3 text-sm mb-4">
              <div><span className="text-slate-500">{t("mar.col_patient")}:</span> <span className="font-mono">{scanFor.patient_uhid}</span></div>
              <div><span className="text-slate-500">{t("mar.col_drug")}:</span> <span className="font-medium">{scanFor.drug} {scanFor.dose}</span></div>
              <div className="text-xs text-slate-500 mt-2">{t("mar.expected_barcode")}: <span className="font-mono">{scanFor.barcode}</span></div>
            </div>
            <Input
              autoFocus
              placeholder={t("mar.scan_placeholder")}
              value={code}
              onChange={(e)=>setCode(e.target.value)}
              onKeyDown={(e)=>e.key === "Enter" && administer()}
              className="font-mono"
              data-testid="barcode-input"
            />
            <div className="flex gap-2 mt-4 justify-end">
              <Button variant="outline" onClick={()=>setScanFor(null)}>{t("common.cancel")}</Button>
              <Button onClick={administer} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="confirm-scan">{t("mar.verify_administer")}</Button>
            </div>
            <div className="mt-3 text-[11px] text-slate-500 flex items-center gap-1"><AlertCircle className="w-3 h-3" /> {t("mar.demo_hint")}</div>
          </Card>
        </div>
      )}
    </div>
  );
}
