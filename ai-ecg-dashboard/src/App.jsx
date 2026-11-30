import { useState, useEffect, useCallback } from "react";
import { Menu, HeartPulse } from "lucide-react";
import Sidebar, { NAV_ITEMS } from "./components/ui/Sidebar";
import StatusIndicator from "./components/ui/StatusIndicator";
import OverviewView from "./components/OverviewView";
import ECGAnalysisView from "./components/ECGAnalysisView";
import ExplainabilityView from "./components/ExplainabilityView";
import SecureReportsView from "./components/SecureReportsView";
import SystemInfoView from "./components/SystemInfoView";
import { api } from "./services/api";
import "./App.css";

export default function App() {
  const [activePage, setActivePage] = useState("overview");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [backendHealth, setBackendHealth] = useState({ status: "checking" });
  const [backendMetadata, setBackendMetadata] = useState(null);

  const [demoRecords, setDemoRecords] = useState([]);
  const [demoLoading, setDemoLoading] = useState(true);
  const [demoError, setDemoError] = useState(null);

  // Shared workstation state across ECG Analysis, Explainability, and Secure Reports
  const [selectedRecordId, setSelectedRecordId] = useState("");
  const [predictionResult, setPredictionResult] = useState(null);
  const [targetClass, setTargetClass] = useState("MI");
  const [explainResult, setExplainResult] = useState(null);

  const initBackend = useCallback(async () => {
    setBackendHealth({ status: "checking" });
    setDemoLoading(true);
    setDemoError(null);

    let healthOk = false;
    try {
      const health = await api.getHealth();
      setBackendHealth(health);
      healthOk = health?.status === "ok";
    } catch {
      setBackendHealth({ status: "offline", device: null });
      setDemoLoading(false);
      return;
    }

    if (healthOk) {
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
    }
  }, []);

  useEffect(() => {
    initBackend();
  }, [initBackend]);

  const handleSelectRecord = (newId) => {
    if (newId !== selectedRecordId) {
      setSelectedRecordId(newId);
      setPredictionResult(null);
      setExplainResult(null);
    }
  };

  const backendOnline = backendHealth?.status === "ok";
  const activeRecord =
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) || null;

  const activeNavLabel = NAV_ITEMS.find((n) => n.id === activePage)?.label || "Overview";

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
          {activePage === "overview" && (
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
              predictionResult={predictionResult}
              setPredictionResult={setPredictionResult}
              onNavigate={setActivePage}
            />
          )}

          {activePage === "explainability" && (
            <ExplainabilityView
              backendOnline={backendOnline}
              demoRecords={demoRecords}
              onRetryInit={initBackend}
              selectedRecordId={selectedRecordId}
              setSelectedRecordId={handleSelectRecord}
              targetClass={targetClass}
              setTargetClass={setTargetClass}
              explainResult={explainResult}
              setExplainResult={setExplainResult}
              onNavigate={setActivePage}
            />
          )}

          {activePage === "secure-reports" && (
            <SecureReportsView
              backendOnline={backendOnline}
              activeRecord={activeRecord}
              predictionResult={predictionResult}
              explainResult={explainResult}
              onRetryInit={initBackend}
              onNavigate={setActivePage}
            />
          )}

          {activePage === "system" && (
            <SystemInfoView
              backendHealth={backendHealth}
              backendMetadata={backendMetadata}
            />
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
