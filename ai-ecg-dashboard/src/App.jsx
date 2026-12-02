import { useState, useEffect, useCallback } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Menu, HeartPulse, ArrowLeft, LogOut, UserCheck } from "lucide-react";
import Sidebar from "./components/ui/Sidebar";
import { ALL_NAV_ITEMS, PAGE_PATH_BY_ID } from "./constants/navigation";
import StatusIndicator from "./components/ui/StatusIndicator";
import { LoadingState } from "./components/ui/StateFeedback";
import OverviewView from "./components/OverviewView";
import ECGAnalysisView from "./components/ECGAnalysisView";
import ReportsView from "./components/ReportsView";
import SecureReportsView from "./components/SecureReportsView";
import SystemInfoView from "./components/SystemInfoView";
import FoundationPlaceholderView from "./components/FoundationPlaceholderView";
import LoginPage from "./components/LoginPage";
import RegisterPage from "./components/RegisterPage";
import SettingsView from "./components/SettingsView";
import ClinicsView from "./components/ClinicsView";
import PatientsView from "./components/PatientsView";
import PatientProfileView from "./components/PatientProfileView";
import MedicalReportReviewView from "./components/MedicalReportReviewView";
import SharedReportsView from "./components/SharedReportsView";
import { api, clearCachedCsrf } from "./services/api";
import "./App.css";

function ProtectedRoute({ authLoading, currentDoctor, children }) {
  const location = useLocation();
  if (authLoading) {
    return (
      <div className="auth-shell">
        <LoadingState message="Verifying doctor session..." />
      </div>
    );
  }
  if (!currentDoctor) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return children;
}

export default function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [backendHealth, setBackendHealth] = useState({ status: "checking" });
  const [backendMetadata, setBackendMetadata] = useState(null);

  const [demoRecords, setDemoRecords] = useState([]);
  const [demoLoading, setDemoLoading] = useState(true);
  const [demoError, setDemoError] = useState(null);

  const [authLoading, setAuthLoading] = useState(true);
  const [currentDoctor, setCurrentDoctor] = useState(null);

  // Shared workstation state across ECG Analysis, Reports, and Secure Sharing
  const [selectedRecordId, setSelectedRecordId] = useState("");
  const [uploadedRecord, setUploadedRecord] = useState(null);
  const [predictionResult, setPredictionResult] = useState(null);
  const [targetClass, setTargetClass] = useState("MI");
  const [explainResult, setExplainResult] = useState(null);
  const [reportType, setReportType] = useState("full");
  const [doctorNotes, setDoctorNotes] = useState("");

  const handleNavigate = useCallback(
    (pageId) => {
      const targetPath = PAGE_PATH_BY_ID[pageId] || "/";
      navigate(targetPath);
    },
    [navigate]
  );

  const fetchBackendState = useCallback(async () => {
    try {
      const health = await api.getHealth();
      setBackendHealth(health);
      if (health?.status !== "ok") {
        setDemoLoading(false);
        setAuthLoading(false);
        return;
      }
    } catch {
      setBackendHealth({ status: "offline", device: null });
      setDemoLoading(false);
      setAuthLoading(false);
      return;
    }

    try {
      const meta = await api.getMetadata();
      setBackendMetadata(meta);
    } catch {
      setBackendMetadata(null);
    }

    try {
      const doc = await api.getMe();
      setCurrentDoctor(doc);
    } catch {
      setCurrentDoctor(null);
    } finally {
      setAuthLoading(false);
    }

    try {
      const records = await api.getDemoRecords();
      setDemoRecords(records);
      setSelectedRecordId((prev) => {
        if (prev && records.some((r) => r.record_id === prev)) return prev;
        return records.length > 0 ? records[0].record_id : "";
      });
    } catch (err) {
      setDemoRecords([]);
      setDemoError(err.message);
    } finally {
      setDemoLoading(false);
    }
  }, []);

  const initBackend = useCallback(() => {
    setBackendHealth({ status: "checking" });
    setDemoLoading(true);
    setDemoError(null);
    return fetchBackendState();
  }, [fetchBackendState]);

  useEffect(() => {
    const timerId = setTimeout(() => {
      fetchBackendState();
    }, 0);
    return () => clearTimeout(timerId);
  }, [fetchBackendState]);

  const handleSelectRecord = (newId) => {
    setUploadedRecord(null);
    if (newId !== selectedRecordId) {
      setSelectedRecordId(newId);
    }
    setPredictionResult(null);
    setExplainResult(null);
    setDoctorNotes("");
  };

  const handleUploadRecord = (rec) => {
    setUploadedRecord(rec);
    setPredictionResult(null);
    setExplainResult(null);
    setDoctorNotes("");
  };

  const handleLogout = async () => {
    try {
      await api.logoutDoctor();
    } catch {
      // Clear local state even if server session already expired
    } finally {
      clearCachedCsrf();
      setCurrentDoctor(null);
      navigate("/login", { replace: true });
    }
  };

  const backendOnline = backendHealth?.status === "ok";
  const isAuthPage = location.pathname === "/login" || location.pathname === "/register";

  if (authLoading && !isAuthPage) {
    return (
      <div className="auth-shell">
        <LoadingState message="Restoring authenticated doctor session..." />
      </div>
    );
  }

  if (isAuthPage) {
    return (
      <Routes>
        <Route
          path="/login"
          element={
            currentDoctor ? (
              <Navigate to="/" replace />
            ) : (
              <LoginPage backendOnline={backendOnline} onAuthSuccess={setCurrentDoctor} />
            )
          }
        />
        <Route
          path="/register"
          element={
            currentDoctor ? (
              <Navigate to="/" replace />
            ) : (
              <RegisterPage backendOnline={backendOnline} onAuthSuccess={setCurrentDoctor} />
            )
          }
        />
      </Routes>
    );
  }

  const activeRecord =
    uploadedRecord ||
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) ||
    null;

  const activeNavLabel = location.pathname.startsWith("/patients/")
    ? "Patient Profile"
    : ALL_NAV_ITEMS.find((n) => n.path === location.pathname)?.label || "Dashboard";

  const secureSharingElement = (
    <SecureReportsView
      key={`${activeRecord?.record_id || "none"}-${currentDoctor?.id || "anon"}`}
      backendOnline={backendOnline}
      activeRecord={activeRecord}
      predictionResult={predictionResult}
      explainResult={explainResult}
      reportType={reportType}
      setReportType={setReportType}
      doctorNotes={doctorNotes}
      currentDoctor={currentDoctor}
      onAuthSuccess={setCurrentDoctor}
      onLogout={handleLogout}
      onRetryInit={initBackend}
      onNavigate={handleNavigate}
    />
  );

  return (
    <ProtectedRoute authLoading={authLoading} currentDoctor={currentDoctor}>
      <div className="app-layout">
        <Sidebar
          backendHealth={backendHealth}
          onRetryHealth={initBackend}
          mobileOpen={mobileMenuOpen}
          onCloseMobile={() => setMobileMenuOpen(false)}
        />

        <div className="main-area">
          {/* Mobile Header */}
          <header className="mobile-header">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <button
                className="mobile-menu-btn"
                onClick={() => setMobileMenuOpen(true)}
                aria-label="Open navigation menu"
              >
                <Menu size={18} />
              </button>
              <div style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 700, fontSize: 14 }}>
                <HeartPulse size={17} color="var(--teal-primary)" />
                <span>ECG Intelligence · {activeNavLabel}</span>
              </div>
            </div>

            <StatusIndicator
              status={backendHealth?.status}
              device={backendHealth?.device}
              onRetry={initBackend}
            />
          </header>

          {/* Desktop Top Bar */}
          <header className="topbar">
            <div className="topbar-meta">
              <span>ECG Intelligence</span>
              <span>/</span>
              <strong>{activeNavLabel}</strong>
              {activeRecord && (
                <>
                  <span>·</span>
                  <span>Record: <strong>{activeRecord.record_id}</strong></span>
                </>
              )}
            </div>

            <div className="topbar-right">
              {currentDoctor && (
                <div className="doctor-session-pill">
                  <UserCheck size={14} color="var(--teal-primary)" />
                  <span>{currentDoctor.full_name}</span>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={handleLogout}
                    title="Sign out"
                  >
                    <LogOut size={13} />
                    Logout
                  </button>
                </div>
              )}
              <StatusIndicator
                status={backendHealth?.status}
                device={backendHealth?.device}
                onRetry={initBackend}
              />
            </div>
          </header>

          <main className="page-container">
            <Routes>
              <Route
                path="/"
                element={
                  <OverviewView
                    backendHealth={backendHealth}
                    backendMetadata={backendMetadata}
                    demoRecords={demoRecords}
                    demoError={demoError}
                    onRetryInit={initBackend}
                    onSelectRecord={handleSelectRecord}
                    onNavigate={handleNavigate}
                  />
                }
              />
              <Route
                path="/clinics"
                element={<ClinicsView currentDoctor={currentDoctor} />}
              />
              <Route path="/patients" element={<PatientsView />} />
              <Route path="/patients/:patientId" element={<PatientProfileView />} />
              <Route
                path="/studies"
                element={
                  <FoundationPlaceholderView
                    title="ECG Studies"
                    description="Persistent 12-lead ECG study uploads linked to patient records."
                    plannedPhase="Phase 4 (ECG Study Management)"
                  />
                }
              />
              <Route
                path="/analysis"
                element={
                  <ECGAnalysisView
                    backendOnline={backendOnline}
                    demoRecords={demoRecords}
                    demoLoading={demoLoading}
                    demoError={demoError}
                    onRetryInit={initBackend}
                    selectedRecordId={selectedRecordId}
                    setSelectedRecordId={handleSelectRecord}
                    uploadedRecord={uploadedRecord}
                    onUploadRecord={handleUploadRecord}
                    onClearUpload={() =>
                      handleSelectRecord(selectedRecordId || demoRecords[0]?.record_id || "")
                    }
                    predictionResult={predictionResult}
                    setPredictionResult={setPredictionResult}
                    targetClass={targetClass}
                    setTargetClass={setTargetClass}
                    explainResult={explainResult}
                    setExplainResult={setExplainResult}
                    onNavigate={handleNavigate}
                  />
                }
              />
              <Route path="/reports/:reportId" element={<MedicalReportReviewView />} />
              <Route
                path="/reports"
                element={
                  <ReportsView
                    backendOnline={backendOnline}
                    activeRecord={activeRecord}
                    predictionResult={predictionResult}
                    explainResult={explainResult}
                    reportType={reportType}
                    setReportType={setReportType}
                    doctorNotes={doctorNotes}
                    setDoctorNotes={setDoctorNotes}
                    onRetryInit={initBackend}
                    onNavigate={handleNavigate}
                  />
                }
              />
              <Route
                path="/shared-with-me"
                element={<SharedReportsView initialTab="inbox" currentDoctor={currentDoctor} />}
              />
              <Route
                path="/sent-reports"
                element={<SharedReportsView initialTab="sent" currentDoctor={currentDoctor} />}
              />
              <Route path="/security-audit" element={secureSharingElement} />
              <Route path="/secure-sharing" element={<Navigate to="/shared-with-me" replace />} />
              <Route
                path="/research"
                element={
                  <div>
                    <div style={{ marginBottom: 14 }}>
                      <button className="btn btn-outline btn-sm" onClick={() => navigate("/")}>
                        <ArrowLeft size={13} />
                        Back to Dashboard
                      </button>
                    </div>
                    <SystemInfoView
                      backendHealth={backendHealth}
                      backendMetadata={backendMetadata}
                    />
                  </div>
                }
              />
              <Route
                path="/settings"
                element={
                  <SettingsView
                    currentDoctor={currentDoctor}
                    onProfileUpdated={setCurrentDoctor}
                    onLogout={handleLogout}
                  />
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </main>

          <footer className="app-footer">
            <span>ECG Intelligence</span>
            <span>Research and educational use only. Not intended for clinical diagnosis.</span>
          </footer>
        </div>
      </div>
    </ProtectedRoute>
  );
}
