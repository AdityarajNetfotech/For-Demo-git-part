import { useEffect, useRef, useState } from "react";
import { Loader2, ZoomIn, ZoomOut, RotateCcw, AlertTriangle, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api, API } from "@/lib/api";

let _csReady = false;

async function setupCornerstone() {
  const cornerstone = (await import("cornerstone-core")).default;
  const cornerstoneWADOImageLoader = (await import("cornerstone-wado-image-loader")).default;
  const dicomParser = (await import("dicom-parser")).default;

  if (!_csReady) {
    cornerstoneWADOImageLoader.external.cornerstone = cornerstone;
    cornerstoneWADOImageLoader.external.dicomParser = dicomParser;
    // Configure with web workers disabled — simpler & avoids decodeTask error in our environment
    try {
      cornerstoneWADOImageLoader.configure({
        useWebWorkers: false,
        beforeSend: () => {},
        decodeConfig: { convertFloatPixelDataToInt: false },
      });
    } catch (e) {
      console.warn("WADO loader configure:", e);
    }
    _csReady = true;
  }
  return { cornerstone, cornerstoneWADOImageLoader };
}

export default function DicomViewer({ attachmentId, filename }) {
  const elRef = useRef(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [cs, setCs] = useState(null);
  const [meta, setMeta] = useState(null);

  useEffect(() => {
    let cancelled = false;
    let csInstance = null;

    async function setup() {
      try {
        const { cornerstone, cornerstoneWADOImageLoader } = await setupCornerstone();
        if (cancelled) return;
        csInstance = cornerstone;
        setCs(cornerstone);

        const token = localStorage.getItem("hms_token");
        // Use Bearer header instead of static query token (API still accepts Bearer for fetch)
        const resp = await fetch(`${API}/lab/attachments/${attachmentId}/download`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const buf = await resp.arrayBuffer();

        // Parse with dicom-parser to extract metadata for display fallback
        try {
          const dicomParser = (await import("dicom-parser")).default;
          const byteArray = new Uint8Array(buf);
          const dataSet = dicomParser.parseDicom(byteArray);
          setMeta({
            patientName: dataSet.string("x00100010") || "—",
            studyDescription: dataSet.string("x00081030") || "—",
            modality: dataSet.string("x00080060") || "—",
            studyDate: dataSet.string("x00080020") || "—",
            rows: dataSet.uint16("x00280010") || 0,
            cols: dataSet.uint16("x00280011") || 0,
          });
        } catch (e) {
          console.warn("Metadata parse failed:", e);
        }

        const blob = new Blob([buf]);
        const imageId = cornerstoneWADOImageLoader.wadouri.fileManager.add(blob);

        if (!elRef.current || cancelled) return;
        cornerstone.enable(elRef.current);

        try {
          const image = await cornerstone.loadImage(imageId);
          if (cancelled) return;
          cornerstone.displayImage(elRef.current, image);
          setLoading(false);
        } catch (loadErr) {
          // Likely a compressed transfer syntax (JPEG2000/RLE) we can't decode without codec workers
          console.warn("Image load failed (compressed transfer syntax?):", loadErr);
          setError("compressed");
          setLoading(false);
        }
      } catch (e) {
        console.error("DICOM setup error:", e);
        if (!cancelled) {
          setError(e.message || "Failed to load DICOM");
          setLoading(false);
        }
      }
    }
    setup();

    return () => {
      cancelled = true;
      try {
        if (csInstance && elRef.current) csInstance.disable(elRef.current);
      } catch { /* ignore */ }
    };
  }, [attachmentId]);

  const zoom = (factor) => {
    if (!cs || !elRef.current) return;
    try {
      const vp = cs.getViewport(elRef.current);
      if (!vp) return;
      vp.scale = Math.max(0.1, vp.scale * factor);
      cs.setViewport(elRef.current, vp);
    } catch { /* ignore */ }
  };

  const reset = () => {
    if (!cs || !elRef.current) return;
    try { cs.reset(elRef.current); } catch { /* ignore */ }
  };

  const downloadOriginal = async () => {
    try {
      const { data } = await api.get(`/lab/attachments/${attachmentId}/sign`);
      window.open(`${API}/lab/attachments/${attachmentId}/download?sig=${encodeURIComponent(data.sig)}&exp=${data.exp}&uid=${encodeURIComponent(data.uid)}`, "_blank", "noopener,noreferrer");
    } catch {
      // fallback no-op
    }
  };

  return (
    <div className="space-y-3" data-testid="dicom-viewer">
      <div className="bg-slate-900 rounded-lg p-2 flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs text-slate-300 px-2">
          <span className="font-mono">{filename}</span>
          <span className="text-slate-500">·</span>
          <span className="text-teal-300">DICOM</span>
          {meta && (
            <>
              <span className="text-slate-500">·</span>
              <span className="text-slate-400">{meta.modality}</span>
              <span className="text-slate-500">·</span>
              <span className="text-slate-400">{meta.cols}×{meta.rows}</span>
            </>
          )}
        </div>
        <div className="flex gap-1">
          <Button size="sm" variant="ghost" onClick={() => zoom(1.25)} className="text-slate-300 hover:text-white hover:bg-slate-800 h-7 w-7 p-0" data-testid="dicom-zoom-in">
            <ZoomIn className="w-3.5 h-3.5" />
          </Button>
          <Button size="sm" variant="ghost" onClick={() => zoom(0.8)} className="text-slate-300 hover:text-white hover:bg-slate-800 h-7 w-7 p-0" data-testid="dicom-zoom-out">
            <ZoomOut className="w-3.5 h-3.5" />
          </Button>
          <Button size="sm" variant="ghost" onClick={reset} className="text-slate-300 hover:text-white hover:bg-slate-800 h-7 w-7 p-0" data-testid="dicom-reset">
            <RotateCcw className="w-3.5 h-3.5" />
          </Button>
          <Button size="sm" variant="ghost" onClick={downloadOriginal} className="text-slate-300 hover:text-white hover:bg-slate-800 h-7 w-7 p-0" data-testid="dicom-download">
            <Download className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {error === "compressed" || (error && meta) ? (
        <div className="bg-slate-900 rounded-lg p-6 text-white" data-testid="dicom-meta-fallback">
          <div className="flex items-center gap-2 mb-3 text-amber-300">
            <AlertTriangle className="w-4 h-4" />
            <span className="text-sm font-medium">In-browser pixel rendering unavailable for this transfer syntax</span>
          </div>
          <div className="text-xs text-slate-400 mb-4">DICOM file received successfully. Use the download button to open in a desktop viewer (Horos, OsiriX, RadiAnt) for full image rendering.</div>
          {meta ? (
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Patient</div><div className="text-slate-200 font-mono">{meta.patientName || "—"}</div></div>
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Study</div><div className="text-slate-200">{meta.studyDescription || "—"}</div></div>
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Modality</div><div className="text-slate-200 font-mono">{meta.modality || "—"}</div></div>
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Date</div><div className="text-slate-200 font-mono">{meta.studyDate || "—"}</div></div>
              <div><div className="text-[10px] uppercase tracking-widest text-slate-500 font-semibold">Dimensions</div><div className="text-slate-200 tabular">{meta.cols} × {meta.rows} px</div></div>
            </div>
          ) : (
            <div className="text-sm text-slate-400">Header parse pending — file is available for download.</div>
          )}
          <Button onClick={downloadOriginal} className="mt-4 bg-teal-600 hover:bg-teal-500 text-white" data-testid="dicom-fallback-download">
            <Download className="w-4 h-4 mr-2" /> Download original
          </Button>
        </div>
      ) : error ? (
        <div className="bg-slate-900 rounded-lg p-12 text-center text-white" data-testid="dicom-error">
          <AlertTriangle className="w-10 h-10 mx-auto text-amber-400 mb-2" />
          <div className="text-sm">Could not render DICOM file</div>
          <div className="text-xs text-slate-400 mt-1">{error}</div>
        </div>
      ) : (
        <div className="relative bg-black rounded-lg overflow-hidden" style={{ height: 480 }}>
          {loading && (
            <div className="absolute inset-0 grid place-items-center text-slate-300 z-10">
              <div className="text-center">
                <Loader2 className="w-8 h-8 animate-spin mx-auto mb-2" />
                <div className="text-xs">Loading DICOM…</div>
              </div>
            </div>
          )}
          <div ref={elRef} className="w-full h-full" data-testid="dicom-canvas" />
        </div>
      )}
    </div>
  );
}
