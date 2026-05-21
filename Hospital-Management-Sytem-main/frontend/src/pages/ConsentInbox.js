import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Inbox, Send, FileText, ShieldOff, Loader2, RefreshCw, Eye, AlertCircle } from "lucide-react";
import { toast } from "sonner";

const STATUS_CLR = {
  REQUESTED: "bg-amber-50 text-amber-800 border-amber-200",
  GRANTED:   "bg-emerald-50 text-emerald-800 border-emerald-200",
  REVOKED:   "bg-rose-50 text-rose-700 border-rose-200",
  EXPIRED:   "bg-slate-50 text-slate-600 border-slate-200",
};

function ConsentRow({ row, onRevoke, onView }) {
  return (
    <Card className="p-4 bg-white" data-testid={`consent-row-${row.id}`}>
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-mono text-xs text-slate-500">{row.id}</span>
            <Badge variant="outline" className={STATUS_CLR[row.status] || STATUS_CLR.EXPIRED}>
              {row.status}
            </Badge>
            <Badge variant="outline" className="bg-orange-50 text-orange-800 border-orange-200">
              {row.purpose_code}
            </Badge>
            {row.direction === "inbound" && row.fetched_count != null && (
              <Badge variant="outline" className="bg-sky-50 text-sky-700 border-sky-200">
                {row.fetched_count} record{row.fetched_count !== 1 && "s"} fetched
              </Badge>
            )}
          </div>
          <div className="text-sm text-slate-700">
            <span className="font-mono text-xs text-slate-500">{row.patient_uhid}</span>
            {row.patient_abha && (
              <span className="ml-2 font-mono text-xs">· ABHA {row.patient_abha}</span>
            )}
          </div>
          <div className="text-xs text-slate-500">
            {row.requested_record_types?.join(" · ")} ·{" "}
            <span className="tabular">{row.created_at?.slice(0, 16).replace("T", " ")}</span>
            {row.revoked_by && <span className="text-rose-700"> · revoked by {row.revoked_by}</span>}
          </div>
        </div>
        <div className="flex gap-2">
          {row.direction === "inbound" && row.fetched_count > 0 && (
            <Button size="sm" variant="outline" onClick={() => onView(row)} data-testid={`view-records-${row.id}`}>
              <Eye className="w-3.5 h-3.5 mr-1.5" />View records
            </Button>
          )}
          {row.status !== "REVOKED" && (
            <Button
              size="sm" variant="outline"
              onClick={() => onRevoke(row)}
              className="text-rose-700 border-rose-200 hover:bg-rose-50"
              data-testid={`revoke-${row.id}`}
            >
              <ShieldOff className="w-3.5 h-3.5 mr-1.5" />Revoke
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

export default function ConsentInbox() {
  const [tab, setTab] = useState("outbound");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const load = async (direction = tab) => {
    setLoading(true);
    try {
      const { data } = await api.get(`/abdm/records/consents?direction=${direction}`);
      setRows(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to load consents");
    } finally { setLoading(false); }
  };

  useEffect(() => { load(tab); /* eslint-disable-next-line */ }, [tab]);

  const revoke = async (row) => {
    if (!window.confirm(`Revoke consent ${row.id}? This cannot be undone.`)) return;
    try {
      await api.post(`/abdm/records/consents/${row.id}/revoke`);
      toast.success(`Revoked · ${row.id}`);
      load(tab);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Revoke failed");
    }
  };

  const viewRecords = async (row) => {
    setDetailLoading(true);
    setDetail({ id: row.id, records: [] });
    try {
      const { data } = await api.get(`/abdm/records/consents/${row.id}`);
      setDetail(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to load records");
      setDetail(null);
    } finally { setDetailLoading(false); }
  };

  const counts = {
    outbound: rows.length,
    inbound:  rows.length,   // each tab shows its own list
  };

  return (
    <div className="space-y-6 fade-up max-w-5xl mx-auto" data-testid="consent-inbox-page">
      <div className="flex items-end justify-between flex-wrap gap-3">
        <div className="flex items-start gap-3">
          <div className="w-11 h-11 rounded-lg bg-orange-100 grid place-items-center text-orange-700">
            <Inbox className="w-5 h-5" />
          </div>
          <div>
            <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">ABDM Consent Inbox</h1>
            <p className="text-sm text-slate-500 mt-1">
              All consent artifacts touching this hospital · revoke at any time · auto-expires per ABDM policy.
            </p>
          </div>
        </div>
        <Button variant="outline" onClick={() => load(tab)} data-testid="consent-refresh-btn">
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />Refresh
        </Button>
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="bg-slate-100">
          <TabsTrigger value="outbound" data-testid="tab-outbound">
            <Send className="w-3.5 h-3.5 mr-1.5" />Outbound · Sharing
          </TabsTrigger>
          <TabsTrigger value="inbound" data-testid="tab-inbound">
            <Inbox className="w-3.5 h-3.5 mr-1.5" />Inbound · Consuming
          </TabsTrigger>
        </TabsList>

        <TabsContent value="outbound" className="mt-4 space-y-3" data-testid="outbound-list">
          <Card className="p-3 bg-amber-50 border-amber-200 text-xs text-amber-900 flex items-start gap-2">
            <AlertCircle className="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
            Consent requests issued BY this hospital to share its records with other ABDM nodes. Revoke instantly blocks downstream access.
          </Card>
          {loading ? (
            <div className="text-slate-500 flex items-center gap-2 py-6"><Loader2 className="w-4 h-4 animate-spin" />Loading…</div>
          ) : rows.length === 0 ? (
            <Card className="p-10 text-center bg-white" data-testid="outbound-empty">
              <FileText className="w-10 h-10 text-slate-300 mx-auto mb-3" />
              <div className="font-medium text-slate-700">No outbound consents yet</div>
              <p className="text-xs text-slate-500 mt-1">Use the Patient Detail page → "Share via consent" to issue one.</p>
            </Card>
          ) : rows.map((r) => (
            <ConsentRow key={r.id} row={r} onRevoke={revoke} onView={viewRecords} />
          ))}
        </TabsContent>

        <TabsContent value="inbound" className="mt-4 space-y-3" data-testid="inbound-list">
          <Card className="p-3 bg-sky-50 border-sky-200 text-xs text-sky-900 flex items-start gap-2">
            <AlertCircle className="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
            Records this hospital pulled FROM the ABDM network for its patients. Revoke deletes our cached copy.
          </Card>
          {loading ? (
            <div className="text-slate-500 flex items-center gap-2 py-6"><Loader2 className="w-4 h-4 animate-spin" />Loading…</div>
          ) : rows.length === 0 ? (
            <Card className="p-10 text-center bg-white" data-testid="inbound-empty">
              <Inbox className="w-10 h-10 text-slate-300 mx-auto mb-3" />
              <div className="font-medium text-slate-700">No inbound pulls yet</div>
              <p className="text-xs text-slate-500 mt-1">Doctors can pull historical records from the Patient Detail page.</p>
            </Card>
          ) : rows.map((r) => (
            <ConsentRow key={r.id} row={r} onRevoke={revoke} onView={viewRecords} />
          ))}
        </TabsContent>
      </Tabs>

      <Dialog open={!!detail} onOpenChange={(o) => { if (!o) setDetail(null); }}>
        <DialogContent className="max-w-2xl max-h-[80vh] overflow-y-auto" data-testid="records-dialog">
          <DialogHeader>
            <DialogTitle>Fetched records · {detail?.id}</DialogTitle>
            <DialogDescription className="text-xs text-slate-500">
              Records pulled from ABDM-participating hospitals under this consent.
            </DialogDescription>
          </DialogHeader>
          {detailLoading ? (
            <div className="text-slate-500 flex items-center gap-2 py-6"><Loader2 className="w-4 h-4 animate-spin" />Loading…</div>
          ) : (
            <div className="space-y-2 mt-2">
              {(detail?.fetched_records || []).map((rec) => (
                <Card key={rec.record_id} className="p-3 bg-white" data-testid={`record-${rec.record_id}`}>
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div className="font-medium text-slate-900 text-sm">{rec.record_type}</div>
                    <Badge variant="outline" className="bg-slate-50 text-slate-700 font-mono text-[10px]">
                      {rec.source_hfr}
                    </Badge>
                  </div>
                  <div className="text-xs text-slate-600 mt-1">{rec.summary}</div>
                  <div className="text-[11px] text-slate-400 tabular mt-1">{rec.issued_at?.slice(0, 10)} · {rec.source_hospital}</div>
                </Card>
              ))}
              {!detail?.fetched_records?.length && (
                <div className="text-sm text-slate-500 py-6 text-center">No records in this consent.</div>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
