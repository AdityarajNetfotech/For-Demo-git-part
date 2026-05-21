import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from "@/components/ui/dialog";
import { Bot, Sparkles, Loader2, FileText, Brain, DollarSign, Eye, Zap } from "lucide-react";
import { toast } from "sonner";

const ICONS = { scribe: FileText, triage: Zap, revenue: DollarSign, vision: Eye };

export default function AIAgentCenter() {
  const [stats, setStats] = useState(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(null);
  const [input, setInput] = useState("");
  const [output, setOutput] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get("/ai-agents/stats").then((r) => setStats(r.data));
  }, []);

  const run = async () => {
    if (!input.trim()) return;
    setBusy(true);
    setOutput("");
    try {
      const { data } = await api.post("/ai-agents/run", { agent_id: active.id, input_text: input });
      setOutput(data.output);
      toast.success(`${active.name} responded · ${data.model}`);
    } catch {
      toast.error("Agent run failed");
    } finally {
      setBusy(false);
    }
  };

  if (!stats) return <div className="text-slate-500">Loading agents…</div>;

  return (
    <div className="space-y-6 fade-up" data-testid="ai-agents-page">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">AI Agent Center</h1>
          <p className="text-sm text-slate-500 mt-1">{stats.total_runs_today} runs today · {stats.total_minutes_saved} minutes saved</p>
        </div>
        <Badge className="bg-emerald-100 text-emerald-800 border-emerald-200" variant="outline">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 mr-1.5 live-dot" /> 4 agents online
        </Badge>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {stats.agents.map((a) => {
          const Icon = ICONS[a.id] || Bot;
          return (
            <Card key={a.id} className="ai-card-glow p-6 text-white relative overflow-hidden" data-testid={`agent-card-${a.id}`}>
              <div className="relative">
                <div className="flex items-start justify-between">
                  <div className="flex items-center gap-3">
                    <div className="w-11 h-11 rounded-lg bg-teal-500/20 border border-teal-400/40 grid place-items-center">
                      <Icon className="w-5 h-5 text-teal-300" />
                    </div>
                    <div>
                      <div className="font-outfit text-xl font-semibold text-white">{a.name}</div>
                      <div className="text-xs text-slate-300">{a.tagline}</div>
                    </div>
                  </div>
                  <Badge className="bg-emerald-500/20 text-emerald-300 border-emerald-400/40 hover:bg-emerald-500/20">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 mr-1.5 live-dot" />{a.status}
                  </Badge>
                </div>

                <div className="grid grid-cols-3 gap-3 mt-5">
                  <div>
                    <div className="text-[10px] uppercase tracking-widest text-slate-400 font-semibold">Runs Today</div>
                    <div className="font-outfit text-2xl font-semibold tabular">{a.today_runs}</div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-widest text-slate-400 font-semibold">Accuracy</div>
                    <div className="font-outfit text-2xl font-semibold tabular text-teal-300">{a.accuracy}%</div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-widest text-slate-400 font-semibold">Time Saved</div>
                    <div className="font-outfit text-2xl font-semibold tabular">{Math.round(a.saved_minutes/60)}h</div>
                  </div>
                </div>

                <div className="flex items-center justify-between mt-5 pt-4 border-t border-slate-700">
                  <div className="text-[11px] font-mono text-slate-400">{a.model} · {a.last_activity}</div>
                  <Button
                    onClick={() => { setActive(a); setOpen(true); setInput(""); setOutput(""); }}
                    className="bg-teal-600 hover:bg-teal-500 text-white"
                    size="sm"
                    data-testid={`run-agent-${a.id}`}
                  >
                    <Sparkles className="w-3.5 h-3.5 mr-1.5" /> Run Agent
                  </Button>
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>{active?.name}</DialogTitle>
            <p className="text-sm text-slate-500">{active?.tagline}</p>
          </DialogHeader>
          <div className="space-y-3">
            <Textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                active?.id === "scribe" ? "Patient: 45 y/o male, c/o chest tightness 2hrs, BP 138/88, HR 92…" :
                active?.id === "triage" ? "ER intake: severe abdominal pain RLQ, T 100.8, WBC pending…" :
                active?.id === "revenue" ? "Encounter: laparoscopic cholecystectomy, OR time 95min, anesthesia 110min…" :
                "CT chest: 4cm opacity right lower lobe, no pleural effusion…"
              }
              className="min-h-[120px]"
              data-testid="agent-input"
            />
            <Button onClick={run} disabled={busy || !input.trim()} className="bg-slate-900 hover:bg-slate-800 text-white" data-testid="agent-submit">
              {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Sparkles className="w-4 h-4 mr-2" />}
              Run {active?.name}
            </Button>
            {output && (
              <Card className="p-4 bg-slate-50 border border-slate-200" data-testid="agent-output">
                <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold mb-2">Output</div>
                <pre className="text-sm text-slate-800 whitespace-pre-wrap font-ibm">{output}</pre>
              </Card>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
