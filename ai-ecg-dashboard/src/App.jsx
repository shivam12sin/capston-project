import { useState, useEffect, useCallback } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Menu, HeartPulse, ArrowLeft, LogIn, LogOut, UserCheck } from "lucide-react";
import Sidebar from "./components/ui/Sidebar";
import { ALL_NAV_ITEMS, PAGE_PATH_BY_ID } from "./constants/navigation";
import StatusIndicator from "./components/ui/StatusIndicator";
import OverviewView from "./components/OverviewView";
import ECGAnalysisView from "./components/ECGAnalysisView";
import ReportsView from "./components/ReportsView";
import SecureReportsView from "./components/SecureReportsView";
import SystemInfoView from "./components/SystemInfoView";
import FoundationPlaceholderView from "./components/FoundationPlaceholderView";
import { api, getAuthToken, clearAuthToken } from "./services/api";
import "./App.css";

export default function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [backendHealth, setBackendHealth] = useState({ status: "checking" });
  const [backendMetadata, setBackendMetadata] = useState(null);

  const [demoRecords, setDemoRecords] = useState([]);
  const [demoLoading, setDemoLoading] = useState(true);
  const [demoError, setDemoError] = useState(null);

  // Shared workstation state across ECG Analysis, Reports, and Secure Sharing
  const [selectedRecordId, setSelectedRecordId] = useState("");
  const [uploadedRecord, setUploadedRecord] = useState(null);
  const [predictionResult, setPredictionResult] = useState(null);
  const [targetClass, setTargetClass] = useState("MI");
  const [explainResult, setExplainResult] = useState(null);
  const [reportType, setReportType] = useState("full");
  const [doctorNotes, setDoctorNotes] = useState("");
  const [currentDoctor, setCurrentDoctor] = useState(null);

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
        return;
      }
    } catch {
      setBackendHealth({ status: "offline", device: null });
      setDemoLoading(false);
      return;
    }

    try {
      const meta = await api.getMetadata();
      setBackendMetadata(meta);
    } catch {
      setBackendMetadata(null);
    }

    if (getAuthToken()) {
      try {
        const doc = await api.getMe();
        setCurrentDoctor(doc);
      } catch {
        clearAuthToken();
        setCurrentDoctor(null);
      }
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
      if (getAuthToken()) {
        await api.logoutDoctor();
      }
    } catch {
      // Clear local session even if server session already expired
    } finally {
      clearAuthToken();
      setCurrentDoctor(null);
    }
  };

  const backendOnline = backendHealth?.status === "ok";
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
            {currentDoctor ? (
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
            ) : (
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => navigate("/shared-with-me")}
              >
                <LogIn size={13} />
                Doctor Sign In
              </button>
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
              path="/patients"
              element={
                <FoundationPlaceholderView
                  title="Patients"
                  description="Clinic-scoped patient directory and registration."
                  plannedPhase="Phase 3 (Clinic & Patient Management)"
                />
              }
            />
            <Route
              path="/patients/:patientId"
              element={
                <FoundationPlaceholderView
                  title="Patient Profile"
                  description="Patient demographics, ECG studies, and report history."
                  plannedPhase="Phase 3 (Clinic & Patient Management)"
                />
              }
            />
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
            <Route path="/shared-with-me" element={secureSharingElement} />
            <Route path="/sent-reports" element={secureSharingElement} />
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
                <FoundationPlaceholderView
                  title="Settings"
                  description="Account security, clinic preferences, and key management settings."
                  plannedPhase="Phase 2 (Authentication & Authorization)"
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
  );
}
