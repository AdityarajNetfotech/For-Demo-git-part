import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { FileSignature, Stethoscope, CheckCircle2, Loader2, FlaskConical } from "lucide-react";
import { toast } from "sonner";
import { useNavigate } from "react-router-dom";

export default function SOAPReview() {
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState({});
  const navigate = useNavigate();

  const load = () => api.get("/opd/pending-soap").then((r) => setRows(r.data));

  useEffect(() => {
    load();
    const onChange = () => load();
    window.addEventListener("hms:hospital-changed", onChange);
    return () => window.removeEventListener("hms:hospital-changed", onChange);
  }, []);

  const sign = async (vid) => {
    setBusy((b) => ({ ...b, [vid]: true }));
    try {
      await api.post(`/opd/visits/${vid}/sign`);
      toast.success("SOAP signed & locked");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Sign failed");
    } finally {
      setBusy((b) => ({ ...b, [vid]: false }));
    }
  };

  return (
    <div className="space-y-6 fade-up" data-testid="soap-review-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">SOAP Notes Review</h1>
        <p className="text-sm text-slate-500 mt-1">Pending notes from AI Scribe awaiting your approval & signature</p>
      </div>

      <Card className="p-5 bg-white">
        {rows.length === 0 ? (
          <div className="text-center py-10 text-slate-500">
            <FileSignature className="w-10 h-10 mx-auto mb-3 text-slate-300" />
            <div className="font-medium">All caught up</div>
            <div className="text-xs mt-1">No SOAP drafts pending sign-off.</div>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {rows.map((v) => (
              <div key={v.id} className="py-4 flex items-start justify-between gap-4" data-testid={`soap-row-${v.id}`}>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1.5">
                    <span className="font-mono text-xs text-slate-500">{v.patient_uhid}</span>
                    <span className="font-medium text-slate-900">{v.patient_name}</span>
                    <Badge variant="outline" className="bg-amber-50 text-amber-800 border-amber-200">Awaiting Sign</Badge>
                  </div>
                  <p className="text-sm text-slate-600 mb-2">
                    <Stethoscope className="w-3.5 h-3.5 inline mr-1.5 text-slate-400" />
                    {v.chief_complaint}
                  </p>
                  {v.soap_assessment && (
                    <div className="text-xs text-slate-700 bg-slate-50 p-2.5 rounded border-l-4 border-l-amber-500">
                      <span className="font-semibold">A: </span>{v.soap_assessment.slice(0, 220)}
                      {v.soap_assessment.length > 220 && "…"}
                    </div>
                  )}
                </div>
                <div className="flex flex-col gap-2 flex-shrink-0">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => navigate("/opd")}
                    data-testid={`open-opd-${v.id}`}
                  >
                    <FlaskConical className="w-3.5 h-3.5 mr-1.5" />Open in OPD
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => sign(v.id)}
                    disabled={busy[v.id]}
                    className="bg-teal-700 hover:bg-teal-800 text-white"
                    data-testid={`sign-${v.id}`}
                  >
                    {busy[v.id] ? <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />}
                    Sign
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
