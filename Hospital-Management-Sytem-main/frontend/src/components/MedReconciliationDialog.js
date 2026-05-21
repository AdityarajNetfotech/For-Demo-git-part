import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import {
  Pill, AlertTriangle, Activity, FileWarning, Sparkles, Loader2, CheckCircle2, RefreshCw, Bot,
  MessageSquare, Send, ChevronDown, ChevronUp, History,
} from "lucide-react";
import { toast } from "sonner";

const SEV = {
  high:     { cls: "bg-rose-50 text-rose-800 border-rose-200",       icon: AlertTriangle },
  moderate: { cls: "bg-amber-50 text-amber-900 border-amber-200",    icon: AlertTriangle },
  low:      { cls: "bg-sky-50 text-sky-800 border-sky-200",          icon: Activity },
};

function SeverityBadge({ level }) {
  const meta = SEV[level] || SEV.moderate;
  const Icon = meta.icon;
  return (
    <Badge variant="outline" className={meta.cls}>
      <Icon className="w-2.5 h-2.5 mr-1" />{level || "moderate"}
    </Badge>
  );
}

export default function MedReconciliationDialog({ open, onOpenChange, patientId }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  // Chat follow-up state
  const [chatTurns, setChatTurns] = useState([]);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const chatBottom = useRef(null);
  // History state
  const [history, setHistory] = useState([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);

  useEffect(() => {
    chatBottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatTurns.length, chatBusy]);

  useEffect(() => {
    if (open) {
      setResult(null);
      setChatTurns([]);
      setChatInput("");
      setHistoryOpen(false);
    }
  }, [open]);

  const loadHistory = async () => {
    setHistoryLoading(true);
    try {
      const { data } = await api.get(`/patients/${patientId}/medication-reconciliation/history`);
      setHistory(data);
    } catch (e) {
      toast.error("Failed to load history");
    } finally { setHistoryLoading(false); }
  };

  const loadChatFor = async (recId) => {
    try {
      const { data } = await api.get(`/patients/${patientId}/medication-reconciliation/chat`, {
        params: { reconciliation_id: recId },
      });
      setChatTurns(data);
    } catch (e) { /* no chat yet */ }
  };

  const run = async () => {
    setBusy(true);
    setResult(null);
    setChatTurns([]);
    try {
      const { data } = await api.post(`/patients/${patientId}/medication-reconciliation`, {});
      setResult(data);
      toast.success(`Reconciliation complete · ${data.model}`);
      loadChatFor(data.id);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Reconciliation failed");
    } finally { setBusy(false); }
  };

  const openHistoryItem = async (item) => {
    setBusy(true);
    setResult(null);
    setChatTurns([]);
    try {
      // The list-history response strips heavy fields; refetch by running a fresh recon is heavy too.
      // Best UX: pull the persisted full doc via the history endpoint (it has all fields).
      // But we stripped them in history; so we fall back to running fresh — or we can add an explicit getter.
      // Simpler: replay the chat for that recon id and surface a lightweight banner.
      setResult({ ...item, recall: true });
      await loadChatFor(item.id);
    } finally { setBusy(false); }
  };

  const sendChat = async () => {
    if (!chatInput.trim() || !result?.id) return;
    const msg = chatInput.trim();
    setChatInput("");
    setChatBusy(true);
    setChatTurns((t) => [...t, { id: `tmp-${Date.now()}`, role: "user", text: msg, created_at: new Date().toISOString() }]);
    try {
      const { data } = await api.post(`/patients/${patientId}/medication-reconciliation/chat`, {
        reconciliation_id: result.id,
        message: msg,
      });
      // Replace optimistic + append assistant
      setChatTurns((prev) => {
        const without = prev.filter((t) => !t.id.startsWith("tmp-"));
        return [...without, ...data.turns];
      });
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Chat failed");
      setChatTurns((prev) => prev.filter((t) => !t.id.startsWith("tmp-")));
    } finally { setChatBusy(false); }
  };

  const suggestions = [
    "Why did you flag this interaction?",
    "Suggest an alternative if eGFR is below 30",
    "What should I monitor in the next 2 weeks?",
  ];

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl max-h-[90vh] overflow-y-auto" data-testid="medrecon-dialog">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-md bg-gradient-to-br from-orange-500 to-rose-500 grid place-items-center text-white">
              <Bot className="w-4 h-4" />
            </div>
            AI Medication Reconciliation
          </DialogTitle>
          <DialogDescription className="text-xs text-slate-500">
            Diff current in-hospital prescriptions against records pulled from other ABDM-participating
            hospitals. Flags duplicates, drug-drug interactions and likely-stopped medications.
          </DialogDescription>
        </DialogHeader>

        {!result && (
          <div className="text-center py-10" data-testid="medrecon-prompt">
            <Sparkles className="w-12 h-12 text-orange-300 mx-auto mb-3" />
            <p className="text-sm text-slate-600 max-w-md mx-auto mb-5">
              Click below to run AI-powered reconciliation. Uses your hospital's current prescriptions
              and all non-revoked external records pulled via ABDM consent.
            </p>
            <Button
              onClick={run} disabled={busy}
              className="bg-gradient-to-r from-orange-600 to-rose-600 hover:from-orange-700 hover:to-rose-700 text-white"
              data-testid="medrecon-run-btn"
            >
              {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Sparkles className="w-4 h-4 mr-2" />}
              {busy ? "Analyzing…" : "Run Reconciliation"}
            </Button>
          </div>
        )}

        {result && (
          <div className="mt-2 space-y-4" data-testid="medrecon-result">
            <div className="flex items-center gap-2 flex-wrap">
              <Badge variant="outline" className="bg-orange-50 text-orange-800 border-orange-200">
                <Bot className="w-2.5 h-2.5 mr-1" />{result.model}
              </Badge>
              <Badge variant="outline" className="bg-slate-50 text-slate-700">
                {result.current_count} current Rx
              </Badge>
              <Badge variant="outline" className="bg-slate-50 text-slate-700">
                {result.external_count} external Rx
              </Badge>
              <Badge variant="outline" className="bg-slate-50 text-slate-500 font-mono text-[10px]">
                {result.id}
              </Badge>
              <div className="ml-auto">
                <Button size="sm" variant="outline" onClick={run} disabled={busy} data-testid="medrecon-rerun-btn">
                  <RefreshCw className="w-3.5 h-3.5 mr-1.5" />Re-run
                </Button>
              </div>
            </div>

            <Card className="p-4 bg-slate-50 border-slate-200" data-testid="medrecon-summary">
              <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-1">Summary</div>
              <p className="text-sm text-slate-800 leading-relaxed">{result.summary}</p>
            </Card>

            {result.duplicates?.length > 0 && (
              <section data-testid="medrecon-duplicates">
                <div className="flex items-center gap-2 mb-2">
                  <Pill className="w-4 h-4 text-rose-600" />
                  <h3 className="font-outfit font-semibold text-slate-900">Possible duplicates ({result.duplicates.length})</h3>
                </div>
                <div className="space-y-2">
                  {result.duplicates.map((d, i) => (
                    <Card key={i} className="p-3 bg-white border-rose-200" data-testid={`medrecon-duplicate-${i}`}>
                      <div className="flex items-start justify-between flex-wrap gap-2">
                        <div>
                          <div className="font-medium text-slate-900">{d.drug}</div>
                          <div className="text-xs text-slate-600 mt-1">{d.reason}</div>
                          <div className="text-[11px] text-slate-400 mt-1 font-mono">
                            current:{d.current_rx_id} · external:{d.external_record_id} @ {d.external_source}
                          </div>
                        </div>
                        <SeverityBadge level={d.severity} />
                      </div>
                    </Card>
                  ))}
                </div>
              </section>
            )}

            {result.interactions?.length > 0 && (
              <section data-testid="medrecon-interactions">
                <div className="flex items-center gap-2 mb-2">
                  <AlertTriangle className="w-4 h-4 text-amber-600" />
                  <h3 className="font-outfit font-semibold text-slate-900">Drug-drug interactions ({result.interactions.length})</h3>
                </div>
                <div className="space-y-2">
                  {result.interactions.map((x, i) => (
                    <Card key={i} className="p-3 bg-white border-amber-200" data-testid={`medrecon-interaction-${i}`}>
                      <div className="flex items-start justify-between flex-wrap gap-2">
                        <div>
                          <div className="font-medium text-slate-900">
                            {x.drug_a} <span className="text-slate-400">×</span> {x.drug_b}
                          </div>
                          <div className="text-xs text-slate-700 mt-1"><strong>Mechanism:</strong> {x.mechanism}</div>
                          <div className="text-xs text-slate-700 mt-1"><strong>Recommend:</strong> {x.recommendation}</div>
                        </div>
                        <SeverityBadge level={x.severity} />
                      </div>
                    </Card>
                  ))}
                </div>
              </section>
            )}

            {result.stopped_meds?.length > 0 && (
              <section data-testid="medrecon-stopped">
                <div className="flex items-center gap-2 mb-2">
                  <FileWarning className="w-4 h-4 text-sky-600" />
                  <h3 className="font-outfit font-semibold text-slate-900">Possibly stopped medications ({result.stopped_meds.length})</h3>
                </div>
                <div className="space-y-2">
                  {result.stopped_meds.map((s, i) => (
                    <Card key={i} className="p-3 bg-white border-sky-200" data-testid={`medrecon-stopped-${i}`}>
                      <div className="text-sm font-medium text-slate-900">{s.drug_hint}</div>
                      <div className="text-xs text-slate-600 mt-1">{s.note}</div>
                      <div className="text-[11px] text-slate-400 mt-1 font-mono">
                        {s.external_source} · issued {s.issued_at?.slice(0, 10)} · {s.external_record_id}
                      </div>
                    </Card>
                  ))}
                </div>
              </section>
            )}

            {result.recommendations?.length > 0 && (
              <section data-testid="medrecon-recommendations">
                <div className="flex items-center gap-2 mb-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                  <h3 className="font-outfit font-semibold text-slate-900">Recommendations</h3>
                </div>
                <Card className="p-4 bg-emerald-50 border-emerald-200">
                  <ul className="list-disc list-inside text-sm text-slate-800 space-y-1.5">
                    {result.recommendations.map((r, i) => <li key={i}>{r}</li>)}
                  </ul>
                </Card>
              </section>
            )}

            {!result.duplicates?.length && !result.interactions?.length && !result.stopped_meds?.length && (
              <Card className="p-6 text-center bg-emerald-50 border-emerald-200">
                <CheckCircle2 className="w-10 h-10 text-emerald-500 mx-auto mb-2" />
                <div className="font-medium text-emerald-900">All clear</div>
                <p className="text-xs text-emerald-700 mt-1">No duplicates, interactions, or stopped meds detected.</p>
              </Card>
            )}

            {/* Conversational follow-up — clinical advisor chat */}
            <section className="border-t border-slate-200 pt-4" data-testid="medrecon-chat-section">
              <div className="flex items-center gap-2 mb-2">
                <MessageSquare className="w-4 h-4 text-orange-600" />
                <h3 className="font-outfit font-semibold text-slate-900">Ask a follow-up</h3>
                <Badge variant="outline" className="ml-2 bg-slate-50 text-slate-500 text-[10px]">
                  Grounded in this analysis · GPT-5.2
                </Badge>
              </div>

              {chatTurns.length === 0 && !chatBusy && (
                <div className="flex flex-wrap gap-1.5 mb-2" data-testid="medrecon-chat-suggestions">
                  {suggestions.map((s, i) => (
                    <Button
                      key={i} size="sm" variant="outline"
                      className="text-[11px] h-7 border-dashed border-slate-300 text-slate-600 hover:bg-orange-50"
                      onClick={() => setChatInput(s)}
                      data-testid={`medrecon-chat-suggestion-${i}`}
                    >
                      {s}
                    </Button>
                  ))}
                </div>
              )}

              <div className="space-y-2 max-h-72 overflow-y-auto bg-slate-50 rounded-lg p-3" data-testid="medrecon-chat-thread">
                {chatTurns.map((t) => (
                  <div key={t.id} className={`flex ${t.role === "user" ? "justify-end" : "justify-start"}`}
                       data-testid={`medrecon-chat-turn-${t.role}`}>
                    <div className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${
                      t.role === "user"
                        ? "bg-orange-600 text-white"
                        : "bg-white border border-slate-200 text-slate-800"
                    }`}>
                      {t.role === "assistant" && (
                        <div className="text-[10px] uppercase tracking-widest text-orange-700 font-semibold mb-1 flex items-center gap-1">
                          <Bot className="w-2.5 h-2.5" />AI Advisor
                        </div>
                      )}
                      <div className="leading-relaxed whitespace-pre-wrap">{t.text}</div>
                    </div>
                  </div>
                ))}
                {chatBusy && (
                  <div className="flex justify-start" data-testid="medrecon-chat-thinking">
                    <div className="rounded-lg px-3 py-2 bg-white border border-slate-200 text-sm text-slate-500 flex items-center gap-2">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />Thinking…
                    </div>
                  </div>
                )}
                {chatTurns.length === 0 && !chatBusy && (
                  <div className="text-center text-xs text-slate-400 py-4">
                    Ask anything about this reconciliation — interactions, dose adjustments, monitoring.
                  </div>
                )}
                <div ref={chatBottom} />
              </div>

              <div className="mt-2 flex gap-2">
                <Input
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); } }}
                  placeholder="Ask the AI advisor…"
                  className="font-normal"
                  data-testid="medrecon-chat-input"
                  disabled={chatBusy || result?.recall}
                />
                <Button
                  onClick={sendChat}
                  disabled={chatBusy || !chatInput.trim() || result?.recall}
                  className="bg-orange-600 hover:bg-orange-700 text-white"
                  data-testid="medrecon-chat-send-btn"
                >
                  {chatBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                </Button>
              </div>
              {result?.recall && (
                <p className="mt-1 text-[11px] text-amber-700 flex items-center gap-1">
                  <History className="w-3 h-3" />Viewing past run · Re-run to enable new follow-ups.
                </p>
              )}
            </section>
          </div>
        )}

        {/* Prior runs — accordion at the bottom */}
        <section className="border-t border-slate-200 pt-3 mt-4" data-testid="medrecon-history-section">
          <button
            onClick={async () => {
              const next = !historyOpen;
              setHistoryOpen(next);
              if (next && history.length === 0) await loadHistory();
            }}
            className="flex items-center gap-2 text-sm font-medium text-slate-700 hover:text-slate-900 transition"
            data-testid="medrecon-history-toggle"
          >
            {historyOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            <History className="w-3.5 h-3.5" />
            Prior runs {history.length > 0 && <Badge variant="outline" className="ml-1 text-[10px]">{history.length}</Badge>}
          </button>
          {historyOpen && (
            <div className="mt-2 space-y-1.5" data-testid="medrecon-history-list">
              {historyLoading ? (
                <div className="text-xs text-slate-500 flex items-center gap-2"><Loader2 className="w-3 h-3 animate-spin" />Loading…</div>
              ) : history.length === 0 ? (
                <div className="text-xs text-slate-500 py-2">No prior runs.</div>
              ) : history.map((h) => (
                <button
                  key={h.id}
                  onClick={() => openHistoryItem(h)}
                  className="w-full text-left flex items-center justify-between gap-2 px-3 py-2 rounded border border-slate-200 bg-white hover:border-orange-300 hover:bg-orange-50/30 transition"
                  data-testid={`medrecon-history-item-${h.id}`}
                >
                  <div className="min-w-0">
                    <div className="text-xs font-mono text-slate-500 truncate">{h.id}</div>
                    <div className="text-xs text-slate-700 truncate">{h.summary}</div>
                  </div>
                  <div className="text-[10px] text-slate-400 tabular text-right flex-shrink-0">
                    <div>{h.generated_at?.slice(0, 16).replace("T", " ")}</div>
                    <div>{h.model} · by {h.generated_by}</div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>
      </DialogContent>
    </Dialog>
  );
}
