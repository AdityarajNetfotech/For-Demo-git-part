import "@/App.css";
import "@/i18n";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider, useAuth } from "@/auth/AuthContext";
import { roleLanding } from "@/auth/landing";
import { HospitalProvider } from "@/context/HospitalContext";
import Login from "@/pages/Login";
import AppLayout from "@/layout/AppLayout";
import Dashboard from "@/pages/Dashboard";
import PatientRegistry from "@/pages/PatientRegistry";
import PatientDetail from "@/pages/PatientDetail";
import OPDWorkbench from "@/pages/OPDWorkbench";
import IPDWards from "@/pages/IPDWards";
import OperationTheater from "@/pages/OperationTheater";
import LabRadiology from "@/pages/LabRadiology";
import Pharmacy from "@/pages/Pharmacy";
import BillingFinance from "@/pages/BillingFinance";
import AIAgentCenter from "@/pages/AIAgentCenter";
import Compliance from "@/pages/Compliance";
import HospitalNetwork from "@/pages/HospitalNetwork";
import SystemHealth from "@/pages/SystemHealth";
import BillingPlans from "@/pages/BillingPlans";
import StaffManagement from "@/pages/StaffManagement";
import MyPatients from "@/pages/MyPatients";
import Appointments from "@/pages/Appointments";
import MAR from "@/pages/MAR";
import VitalsEntry from "@/pages/VitalsEntry";
import PatientPortal from "@/pages/PatientPortal";
import PendingRxQueue from "@/pages/PendingRxQueue";
import ClaimsManagement from "@/pages/ClaimsManagement";
import LabResultEntry from "@/pages/LabResultEntry";
import SOAPReview from "@/pages/SOAPReview";
import LabTracking from "@/pages/LabTracking";
import ChainAttestation from "@/pages/ChainAttestation";
import ComplianceSLA from "@/pages/ComplianceSLA";
import WebhookManager from "@/pages/WebhookManager";
import WebhookOnboard from "@/pages/WebhookOnboard";
import WebhookDeliveries from "@/pages/WebhookDeliveries";
import SSOCallback from "@/pages/SSOCallback";
import SSOAdmin from "@/pages/SSOAdmin";
import ABDMSettings from "@/pages/ABDMSettings";
import ConsentInbox from "@/pages/ConsentInbox";
import StatusPage from "@/pages/StatusPage";
import PWAInstallPrompt from "@/components/PWAInstallPrompt";
import { Toaster } from "@/components/ui/sonner";

function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="min-h-screen grid place-items-center text-slate-500">Loading…</div>;
  if (!user) return <Navigate to="/login" replace />;
  return children;
}

function PublicOnly({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="min-h-screen grid place-items-center text-slate-500">Loading…</div>;
  if (user) return <Navigate to={roleLanding(user)} replace />;
  return children;
}

function HomeRedirect() {
  const { user } = useAuth();
  return <Navigate to={roleLanding(user)} replace />;
}

export default function App() {
  return (
    <div className="App">
      <AuthProvider>
        <HospitalProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
              <Route path="/status" element={<StatusPage />} />
              <Route path="/sso/callback" element={<SSOCallback />} />
              <Route path="/" element={<Protected><AppLayout /></Protected>}>
                <Route index element={<HomeRedirect />} />
                <Route path="dashboard"  element={<Dashboard />} />
                <Route path="patients"   element={<PatientRegistry />} />
                <Route path="patients/:pid" element={<PatientDetail />} />
                <Route path="opd"        element={<OPDWorkbench />} />
                <Route path="ipd"        element={<IPDWards />} />
                <Route path="ot"         element={<OperationTheater />} />
                <Route path="lab"        element={<LabRadiology />} />
                <Route path="pharmacy"   element={<Pharmacy />} />
                <Route path="billing"    element={<BillingFinance />} />
                <Route path="ai-agents"  element={<AIAgentCenter />} />
                <Route path="compliance" element={<Compliance />} />
                <Route path="network"        element={<HospitalNetwork />} />
                <Route path="system-health"  element={<SystemHealth />} />
                <Route path="plans"          element={<BillingPlans />} />
                <Route path="staff"          element={<StaffManagement />} />
                <Route path="my-patients"    element={<MyPatients />} />
                <Route path="appointments"   element={<Appointments />} />
                <Route path="mar"            element={<MAR />} />
                <Route path="vitals"         element={<VitalsEntry />} />
                <Route path="portal"         element={<PatientPortal />} />
                <Route path="rx-queue"       element={<PendingRxQueue />} />
                <Route path="claims"         element={<ClaimsManagement />} />
                <Route path="lab-entry"      element={<LabResultEntry />} />
                <Route path="soap-review"    element={<SOAPReview />} />
                <Route path="lab-tracking"   element={<LabTracking />} />
                <Route path="attestation"    element={<ChainAttestation />} />
                <Route path="sla"            element={<ComplianceSLA />} />
                <Route path="webhooks"       element={<WebhookManager />} />
                <Route path="webhooks/onboard" element={<WebhookOnboard />} />
                <Route path="webhooks/:wid/deliveries" element={<WebhookDeliveries />} />
                <Route path="admin/sso"      element={<SSOAdmin />} />
                <Route path="admin/abdm"     element={<ABDMSettings />} />
                <Route path="admin/abdm/consents" element={<ConsentInbox />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
          <Toaster richColors position="top-right" />
          <PWAInstallPrompt />
        </HospitalProvider>
      </AuthProvider>
    </div>
  );
}
