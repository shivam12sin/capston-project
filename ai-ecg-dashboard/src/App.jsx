import { useState, useEffect, useCallback } from "react";
import { Menu, HeartPulse, ArrowLeft } from "lucide-react";
import Sidebar from "./components/ui/Sidebar";
import { NAV_ITEMS } from "./constants/navigation";
import StatusIndicator from "./components/ui/StatusIndicator";
import OverviewView from "./components/OverviewView";
import ECGAnalysisView from "./components/ECGAnalysisView";
import ReportsView from "./components/ReportsView";
import SecureReportsView from "./components/SecureReportsView";
import SystemInfoView from "./components/SystemInfoView";
import { api } from "./services/api";
import "./App.css";

export default function App() {
  const [activePage, setActivePage] = useState("dashboard");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [backendHealth, setBackendHealth] = useState({ status: "checking" });
  const [backendMetadata, setBackendMetadata] = useState(null);

  const [demoRecords, setDemoRecords] = useState([]);
  const [demoLoading, setDemoLoading] = useState(true);
  const [demoError, setDemoError] = useState(null);

  // Shared workstation state across ECG Analysis, Reports, and Secure Transmission
  const [selectedRecordId, setSelectedRecordId] = useState("");
  const [uploadedRecord, setUploadedRecord] = useState(null);
  const [predictionResult, setPredictionResult] = useState(null);
  const [targetClass, setTargetClass] = useState("MI");
  const [explainResult, setExplainResult] = useState(null);
  const [reportType, setReportType] = useState("full");
  const [doctorNotes, setDoctorNotes] = useState("");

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

  const backendOnline = backendHealth?.status === "ok";
  const activeRecord =
    uploadedRecord ||
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) ||
    null;

  const activeNavLabel =
    activePage === "system"
      ? "System & Research"
      : NAV_ITEMS.find((n) => n.id === activePage)?.label || "Dashboard";

  return (
    <div className="app-layout">
      <Sidebar
        activePage={activePage}
        onSelectPage={setActivePage}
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
              <span>AI-ECG · {activeNavLabel}</span>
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
            <span>ECG Research Workstation</span>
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
            <StatusIndicator
              status={backendHealth?.status}
              device={backendHealth?.device}
              onRetry={initBackend}
            />
          </div>
        </header>

        <main className="page-container">
          {activePage === "dashboard" && (
            <OverviewView
              backendHealth={backendHealth}
              backendMetadata={backendMetadata}
              demoRecords={demoRecords}
              demoError={demoError}
              onRetryInit={initBackend}
              onNavigate={setActivePage}
            />
          )}

          {activePage === "analysis" && (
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
              onClearUpload={() => handleSelectRecord(selectedRecordId || demoRecords[0]?.record_id || "")}
              predictionResult={predictionResult}
              setPredictionResult={setPredictionResult}
              targetClass={targetClass}
              setTargetClass={setTargetClass}
              explainResult={explainResult}
              setExplainResult={setExplainResult}
              onNavigate={setActivePage}
            />
          )}

          {activePage === "reports" && (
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
              onNavigate={setActivePage}
            />
          )}

          {activePage === "secure-reports" && (
            <SecureReportsView
              key={activeRecord?.record_id || "none"}
              backendOnline={backendOnline}
              activeRecord={activeRecord}
              predictionResult={predictionResult}
              explainResult={explainResult}
              reportType={reportType}
              setReportType={setReportType}
              doctorNotes={doctorNotes}
              onRetryInit={initBackend}
              onNavigate={setActivePage}
            />
          )}

          {activePage === "system" && (
            <div>
              <div style={{ marginBottom: 14 }}>
                <button className="btn btn-outline btn-sm" onClick={() => setActivePage("dashboard")}>
                  <ArrowLeft size={13} />
                  Back to Dashboard
                </button>
              </div>
              <SystemInfoView
                backendHealth={backendHealth}
                backendMetadata={backendMetadata}
              />
            </div>
          )}
        </main>

        <footer className="app-footer">
          <span>
            AI-ECG Capstone Research Prototype · PTB-XL v1.0.3 (100 Hz) · Fold 9 Validation
          </span>
          <span>
            Research and educational prototype only — not for clinical diagnostic use
          </span>
        </footer>
      </div>
    </div>
  );
}
