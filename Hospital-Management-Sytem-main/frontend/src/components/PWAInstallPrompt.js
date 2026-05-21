import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Download, X } from "lucide-react";

/**
 * Surfaces the browser's `beforeinstallprompt` event as a dismissible
 * bottom-right card. Only renders when the OS/browser deems the app
 * installable AND the user hasn't dismissed it this session.
 */
export default function PWAInstallPrompt() {
  const [evt, setEvt] = useState(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const dismissed = sessionStorage.getItem("hms_pwa_dismissed");
    if (dismissed) return;
    const handler = (e) => {
      e.preventDefault();
      setEvt(e);
      setOpen(true);
    };
    window.addEventListener("beforeinstallprompt", handler);
    return () => window.removeEventListener("beforeinstallprompt", handler);
  }, []);

  const install = async () => {
    if (!evt) return;
    evt.prompt();
    const choice = await evt.userChoice;
    if (choice?.outcome === "accepted") {
      setOpen(false);
      setEvt(null);
    }
  };

  const dismiss = () => {
    sessionStorage.setItem("hms_pwa_dismissed", "1");
    setOpen(false);
  };

  if (!open || !evt) return null;

  return (
    <div
      data-testid="pwa-install-prompt"
      className="fixed bottom-4 left-4 z-[10000] w-[320px] rounded-lg border border-slate-200 bg-white shadow-xl p-4 fade-up"
    >
      <div className="flex items-start gap-3">
        <div className="w-10 h-10 rounded-lg bg-teal-600 grid place-items-center text-white flex-shrink-0">
          <Download className="w-5 h-5" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="font-outfit font-semibold text-slate-900 text-sm">Install Meridian HMS</div>
          <div className="text-xs text-slate-500 mt-0.5">Add to your home screen for offline-friendly access and faster bedside response.</div>
        </div>
        <button
          onClick={dismiss}
          aria-label="Dismiss"
          data-testid="pwa-dismiss-btn"
          className="text-slate-400 hover:text-slate-700 -mt-1 -mr-1"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
      <div className="flex justify-end gap-2 mt-3">
        <Button size="sm" variant="outline" onClick={dismiss} className="h-8 text-xs">Not now</Button>
        <Button size="sm" onClick={install} className="h-8 text-xs bg-teal-700 hover:bg-teal-800 text-white" data-testid="pwa-install-btn">
          Install
        </Button>
      </div>
    </div>
  );
}
