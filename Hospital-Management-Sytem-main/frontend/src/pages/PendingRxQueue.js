import { useEffect, useRef, useState } from "react";
import { api, API } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Pill, ScanLine, Loader2, QrCode, Camera, CameraOff } from "lucide-react";
import { toast } from "sonner";
import { Html5Qrcode } from "html5-qrcode";

export default function PendingRxQueue() {
  const [rows, setRows] = useState([]);
  const [scanFor, setScanFor] = useState(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [qrInput, setQrInput] = useState("");
  const [qrOpen, setQrOpen] = useState(false);
  const [webcamOn, setWebcamOn] = useState(false);
  const scannerRef = useRef(null);
  const SCANNER_ID = "rx-qr-reader";

  const load = () => api.get("/rx-queue").then((r) => setRows(r.data));
  useEffect(() => { load(); }, []);

  const dispense = async () => {
    if (!scanFor) return;
    setBusy(true);
    try {
      const { data } = await api.post("/rx-queue/dispense", { prescription_id: scanFor.id, barcode_scanned: code.trim() || undefined });
      toast.success(`Dispensed: ${data.drug} (Batch ${data.batch})`);
      setScanFor(null); setCode("");
      load();
    } catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
    finally { setBusy(false); }
  };

  const dispenseByQR = async () => {
    if (!qrInput.trim()) return;
    setBusy(true);
    try {
      const payload = JSON.parse(qrInput.trim());
      const { data } = await api.post("/rx-queue/dispense-by-qr", { qr_payload: payload, quantity: 1 });
      toast.success(`QR dispensed: ${data.drug} (Batch ${data.batch})`);
      setQrInput(""); setQrOpen(false);
      await stopWebcam();
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || (e instanceof SyntaxError ? "Invalid QR JSON" : "Failed"));
    } finally { setBusy(false); }
  };

  const startWebcam = async () => {
    try {
      const scanner = new Html5Qrcode(SCANNER_ID);
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 240, height: 240 } },
        (decoded) => {
          setQrInput(decoded);
          toast.success("QR captured — review & dispense");
          stopWebcam();
        },
        () => { /* per-frame errors are normal */ }
      );
      setWebcamOn(true);
    } catch (e) {
      toast.error("Camera unavailable — paste JSON manually");
      setWebcamOn(false);
    }
  };

  const stopWebcam = async () => {
    try {
      if (scannerRef.current) {
        await scannerRef.current.stop().catch(() => {});
        await scannerRef.current.clear().catch(() => {});
      }
    } catch { /* ignore */ }
    scannerRef.current = null;
    setWebcamOn(false);
  };

  useEffect(() => {
    if (!qrOpen) { stopWebcam(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qrOpen]);

  return (
    <div className="space-y-6 fade-up" data-testid="rx-queue-page">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Pending Prescriptions</h1>
          <p className="text-sm text-slate-500 mt-1">{rows.length} prescriptions awaiting dispense · FIFO/FEFO auto-routing</p>
        </div>
        <Button variant="outline" onClick={() => setQrOpen(true)} data-testid="open-qr-scanner-btn">
          <QrCode className="w-4 h-4 mr-2" />Scan QR Rx
        </Button>
      </div>

      <Card className="p-5 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="rx-queue-table">
            <thead><tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
              <th className="py-3 pr-4 font-semibold">RX ID</th><th className="py-3 pr-4 font-semibold">Patient</th><th className="py-3 pr-4 font-semibold">Drug</th><th className="py-3 pr-4 font-semibold">Dose</th><th className="py-3 pr-4 font-semibold">Frequency</th><th className="py-3 pr-4 font-semibold">Prescribed</th><th className="py-3 pr-4 font-semibold">Action</th>
            </tr></thead>
            <tbody>{rows.map((rx) => (
              <tr key={rx.id} className="border-b border-slate-100 hover:bg-slate-50" data-testid={`rx-row-${rx.id}`}>
                <td className="py-3 pr-4 font-mono text-xs">{rx.id}</td>
                <td className="py-3 pr-4 font-mono text-xs">{rx.patient_uhid}</td>
                <td className="py-3 pr-4 font-medium text-slate-900 inline-flex items-center gap-1.5"><Pill className="w-3.5 h-3.5 text-teal-600" />{rx.drug}</td>
                <td className="py-3 pr-4 tabular">{rx.dose}</td>
                <td className="py-3 pr-4 font-mono text-xs">{rx.frequency}</td>
                <td className="py-3 pr-4 text-slate-500 tabular">{rx.prescribed_by} · {rx.date}</td>
                <td className="py-3 pr-4">
                  <Button size="sm" onClick={()=>{setScanFor(rx); setCode("");}} className="bg-slate-900 hover:bg-slate-800 text-white" data-testid={`dispense-rx-${rx.id}`}>
                    <ScanLine className="w-3.5 h-3.5 mr-1.5" />Dispense
                  </Button>
                </td>
              </tr>
            ))}{rows.length === 0 && <tr><td colSpan={7} className="py-10 text-center text-slate-500">All prescriptions dispensed 👍</td></tr>}</tbody>
          </table>
        </div>
      </Card>

      {scanFor && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm grid place-items-center z-50">
          <Card className="p-6 max-w-md w-full mx-4">
            <div className="flex items-center gap-2 mb-3"><ScanLine className="w-5 h-5 text-teal-600" /><h3 className="font-outfit text-lg font-medium">Dispense — Scan Drug Barcode</h3></div>
            <div className="bg-slate-50 rounded p-3 text-sm mb-4">
              <div><span className="text-slate-500">Patient:</span> <span className="font-mono">{scanFor.patient_uhid}</span></div>
              <div><span className="text-slate-500">Rx:</span> <span className="font-medium">{scanFor.drug} {scanFor.dose}</span></div>
              <div className="text-xs text-slate-500 mt-2">FEFO: system will auto-pick earliest-expiring matching stock</div>
            </div>
            <Input
              autoFocus placeholder="Scan SKU barcode (optional — leave blank to auto-pick)"
              value={code} onChange={(e)=>setCode(e.target.value)}
              onKeyDown={(e)=>e.key === "Enter" && dispense()}
              className="font-mono" data-testid="dispense-barcode"
            />
            <div className="flex gap-2 mt-4 justify-end">
              <Button variant="outline" onClick={()=>setScanFor(null)}>Cancel</Button>
              <Button onClick={dispense} disabled={busy} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="confirm-dispense">
                {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : null} Dispense
              </Button>
            </div>
          </Card>
        </div>
      )}

      {/* QR scanner — pharmacist pastes QR-decoded JSON */}
      <Dialog open={qrOpen} onOpenChange={setQrOpen}>
        <DialogContent className="max-w-lg" data-testid="qr-scanner-dialog">
          <DialogHeader>
            <DialogTitle>Scan ePrescription QR</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <p className="text-xs text-slate-500">
              Use the device camera to scan the patient's prescription QR, OR paste the decoded JSON manually.
            </p>
            <div className="flex gap-2">
              {!webcamOn ? (
                <Button size="sm" variant="outline" onClick={startWebcam} data-testid="start-webcam-btn">
                  <Camera className="w-3.5 h-3.5 mr-1.5" />Use Camera
                </Button>
              ) : (
                <Button size="sm" variant="outline" onClick={stopWebcam} data-testid="stop-webcam-btn">
                  <CameraOff className="w-3.5 h-3.5 mr-1.5" />Stop Camera
                </Button>
              )}
            </div>
            <div id={SCANNER_ID} className={webcamOn ? "rounded-lg overflow-hidden border border-slate-300" : "hidden"} data-testid="webcam-scanner-container" />
            <textarea
              className="w-full p-3 border border-slate-200 rounded-md font-mono text-xs min-h-[120px]"
              placeholder='{"rx_id":"RX-12345","exp":...,"sig":"...","iss":"meridian-hms","ver":1}'
              value={qrInput}
              onChange={(e) => setQrInput(e.target.value)}
              data-testid="qr-payload-input"
            />
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => { setQrOpen(false); setQrInput(""); }}>Cancel</Button>
              <Button onClick={dispenseByQR} disabled={busy || !qrInput.trim()} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="qr-dispense-btn">
                {busy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <QrCode className="w-4 h-4 mr-2" />}
                Validate & Dispense
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
