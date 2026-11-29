import { useState, useEffect } from "react";
import { Activity, ShieldCheck, Info, HeartPulse } from "lucide-react";
import DiagnosisView from "./components/DiagnosisView";
import SecureReportsView from "./components/SecureReportsView";
import SystemInfoView from "./components/SystemInfoView";
import { api } from "./services/api";
import "./App.css";

export default function App() {
  const [activeTab, setActiveTab] = useState("diagnosis"); // "diagnosis" | "transmission" | "info"
  const [demoRecords, setDemoRecords] = useState([]);
  const [selectedRecordId, setSelectedRecordId] = useState("PTB-XL-VAL-08");
  const [predictionResult, setPredictionResult] = useState(null);
  const [explainResult, setExplainResult] = useState(null);
  const [backendHealth, setBackendHealth] = useState(null);
  const [backendMetadata, setBackendMetadata] = useState(null);

  useEffect(() => {
    async function init() {
      try {
        const health = await api.getHealth();
        setBackendHealth(health);
      } catch {
        setBackendHealth({ status: "offline", device: "N/A" });
      }

      try {
        const meta = await api.getMetadata();
        setBackendMetadata(meta);
      } catch {
        // Optional metadata
      }

      try {
        const records = await api.getDemoRecords();
        setDemoRecords(records);
        if (records.length > 0) {
          setSelectedRecordId(records[0].record_id);
        }
      } catch {
        // Handled in view
      }
    }
    init();
  }, []);

  const activeRecord =
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) || demoRecords[0];

  const isOnline = backendHealth?.status === "ok";

  return (
    <div className="app-shell">
      <header className="navbar">
        <div className="nav-brand">
          <div className="nav-brand-icon">
            <HeartPulse size={18} />
          </div>
          <span>AI-ECG Clinical</span>
        </div>

        <nav className="nav-tabs" aria-label="Main navigation">
          <button
            className={`nav-tab ${activeTab === "diagnosis" ? "active" : ""}`}
            onClick={() => setActiveTab("diagnosis")}
          >
            <Activity size={15} />
            ECG Diagnosis
          </button>
          <button
            className={`nav-tab ${activeTab === "transmission" ? "active" : ""}`}
            onClick={() => setActiveTab("transmission")}
          >
            <ShieldCheck size={15} />
            Secure Transmission
          </button>
          <button
            className={`nav-tab ${activeTab === "info" ? "active" : ""}`}
            onClick={() => setActiveTab("info")}
          >
            <Info size={15} />
            System Info
          </button>
        </nav>

        <div className={`status-pill-dot ${isOnline ? "online" : "offline"}`}>
          <span className="dot" />
          {isOnline ? `Online (${backendHealth.device})` : "Offline"}
        </div>
      </header>

      <main className="workspace">
        {activeTab === "diagnosis" && (
          <DiagnosisView
            demoRecords={demoRecords}
            selectedRecordId={selectedRecordId}
            setSelectedRecordId={setSelectedRecordId}
            predictionResult={predictionResult}
            setPredictionResult={setPredictionResult}
            explainResult={explainResult}
            setExplainResult={setExplainResult}
            onGoToTransmission={() => setActiveTab("transmission")}
          />
        )}

        {activeTab === "transmission" && (
          <SecureReportsView
            activeRecord={activeRecord}
            predictionResult={predictionResult}
            explainResult={explainResult}
          />
        )}

        {activeTab === "info" && (
          <SystemInfoView
            backendHealth={backendHealth}
            backendMetadata={backendMetadata}
          />
        )}
      </main>

      <footer className="app-footer">
        <span>AI-ECG Clinical Decision Support &amp; Secure Reporting</span>
        <span>Research prototype only — not for clinical diagnosis</span>
      </footer>
    </div>
  );
}
