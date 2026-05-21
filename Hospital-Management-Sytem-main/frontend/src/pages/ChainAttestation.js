import { useState } from "react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ShieldCheck, Download, FileSignature, Loader2 } from "lucide-react";
import { API } from "@/lib/api";
import { toast } from "sonner";

export default function ChainAttestation() {
  const [busy, setBusy] = useState(false);
  const [pdfUrl, setPdfUrl] = useState(null);
  const [meta, setMeta] = useState(null);

  const generate = async () => {
    setBusy(true);
    setPdfUrl(null); setMeta(null);
    try {
      const resp = await fetch(`${API}/compliance/attestation.pdf`, {
        headers: { Authorization: `Bearer ${localStorage.getItem("hms_token")}` },
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const fingerprint = resp.headers.get("X-Document-Fingerprint");
      const chainOk = resp.headers.get("X-Chain-Ok") === "true";
      const blob = await resp.blob();
      setPdfUrl(URL.createObjectURL(blob));
      setMeta({ fingerprint, chainOk, size: blob.size });
      toast.success(chainOk ? "Chain VERIFIED" : "Chain BROKEN — review required");
    } catch (e) {
      toast.error("Failed to generate attestation");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6 fade-up" data-testid="attestation-page">
      <div>
        <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Audit Chain Attestation</h1>
        <p className="text-sm text-slate-500 mt-1">Compliance Officer · HIPAA §164.312(b) · ISO/IEC 27001 A.12.4</p>
      </div>

      <Card className="p-6 bg-white">
        <div className="flex items-start gap-4 mb-5">
          <div className="w-12 h-12 rounded-xl bg-teal-50 grid place-items-center flex-shrink-0">
            <ShieldCheck className="w-6 h-6 text-teal-600" />
          </div>
          <div className="flex-1">
            <h2 className="font-outfit text-xl font-medium text-slate-900">Generate Chain Attestation PDF</h2>
            <p className="text-sm text-slate-600 mt-1">
              Walks the entire audit-log Merkle checkpoint chain plus the tail and produces a single-page PDF
              certifying integrity. The document carries an embedded SHA-256 fingerprint over the chain state at
              the moment of generation, providing non-repudiable evidence for auditors.
            </p>
          </div>
        </div>

        <Button onClick={generate} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="generate-attestation-btn">
          {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <FileSignature className="w-4 h-4 mr-2" />}
          Generate & Download
        </Button>

        {meta && (
          <div className="mt-5 p-4 rounded-lg border border-slate-200 bg-slate-50" data-testid="attestation-meta">
            <div className="flex items-center justify-between mb-3">
              <Badge variant="outline" className={meta.chainOk ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-rose-50 text-rose-700 border-rose-200"}>
                {meta.chainOk ? "VERIFIED" : "BROKEN"}
              </Badge>
              <span className="text-xs text-slate-500 tabular">{(meta.size / 1024).toFixed(1)} KB</span>
            </div>
            <div className="text-xs uppercase tracking-widest text-slate-500 font-semibold">Document Fingerprint (SHA-256)</div>
            <div className="font-mono text-[11px] text-slate-700 break-all mt-1.5">{meta.fingerprint}</div>
            {pdfUrl && (
              <a href={pdfUrl} target="_blank" rel="noopener noreferrer" className="inline-block mt-3" data-testid="open-attestation-pdf">
                <Button size="sm" variant="outline">
                  <Download className="w-3.5 h-3.5 mr-1.5" />Open PDF
                </Button>
              </a>
            )}
          </div>
        )}
      </Card>

      <Card className="p-5 bg-white">
        <h3 className="font-outfit font-medium text-slate-900 mb-3">What's in the document</h3>
        <ul className="text-sm text-slate-700 space-y-2 list-disc pl-5">
          <li>Status banner: VERIFIED (green) or BROKEN (red) with optional break point</li>
          <li>Chain summary table: total events, latest sequence, latest row hash, checkpoint count, latest Merkle root</li>
          <li>Recent checkpoint chain (last 8) with hashes and timestamps</li>
          <li>Officer attestation paragraph signed by the current user with IP & timestamp</li>
          <li>Document fingerprint — SHA-256 over all summary inputs (any tampering breaks it)</li>
          <li>HTTP headers <code>X-Document-Fingerprint</code> and <code>X-Chain-Ok</code> for programmatic verification</li>
        </ul>
      </Card>
    </div>
  );
}
