import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Users, AlertCircle } from "lucide-react";

export default function MyPatients() {
  const [rows, setRows] = useState([]);
  const nav = useNavigate();

  useEffect(() => { api.get("/doctor/my-patients").then((r) => setRows(r.data)); }, []);

  const riskBadge = (r) => r === "High" ? "bg-rose-600 text-white border-rose-600 hover:bg-rose-700" :
                          r === "Medium" ? "bg-amber-100 text-amber-900 border-amber-200" :
                                          "bg-emerald-100 text-emerald-800 border-emerald-200";

  return (
    <div className="space-y-6 fade-up" data-testid="my-patients-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">My Patients</h1>
        <p className="text-sm text-slate-500 mt-1">{rows.length} active assigned patients</p>
      </div>

      <Card className="p-5 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="my-patients-table">
            <thead><tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
              <th className="py-3 pr-4 font-semibold">UHID</th><th className="py-3 pr-4 font-semibold">Name</th><th className="py-3 pr-4 font-semibold">Department</th><th className="py-3 pr-4 font-semibold">Risk</th><th className="py-3 pr-4 font-semibold">Last Visit</th><th className="py-3 pr-4 font-semibold">Next Follow-up</th>
            </tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.id} onClick={()=>nav(`/patients/${p.id}`)} className="border-b border-slate-100 hover:bg-teal-50/50 cursor-pointer" data-testid={`mp-row-${p.uhid}`}>
                <td className="py-3 pr-4 font-mono text-xs">{p.uhid}</td>
                <td className="py-3 pr-4 font-medium text-slate-900">{p.name}</td>
                <td className="py-3 pr-4 text-slate-700">{p.department}</td>
                <td className="py-3 pr-4">
                  <Badge variant="outline" className={riskBadge(p.risk)}>
                    {p.risk === "High" && <AlertCircle className="w-3 h-3 mr-1" />}{p.risk}
                  </Badge>
                </td>
                <td className="py-3 pr-4 text-slate-600 tabular">{p.last_visit}</td>
                <td className="py-3 pr-4 text-slate-600 tabular">{p.next_followup}</td>
              </tr>
            ))}{rows.length === 0 && <tr><td colSpan={6} className="py-10 text-center text-slate-500">No patients assigned yet.</td></tr>}</tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
