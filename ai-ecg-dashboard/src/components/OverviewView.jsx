import {
  Activity,
  BrainCircuit,
  Database,
  ShieldCheck,
  ArrowRight,
  Lock,
  BookOpen,
} from "lucide-react";
import PageHeader from "./ui/PageHeader";
import MetricCard from "./ui/MetricCard";
import SectionCard from "./ui/SectionCard";
import WorkflowStepper from "./ui/WorkflowStepper";
import { ErrorState } from "./ui/StateFeedback";

const DOCTOR_WORKFLOW_STEPS = [
  {
    title: "Select Sample ECG",
    description: "Choose a PTB-XL Fold 9 12-lead recording (100 Hz, 10s)",
    status: "active",
  },
  {
    title: "AI Diagnosis",
    description: "Run Baseline 1D CNN across 5 superclasses (T=1.113)",
    status: "active",
  },
  {
    title: "1D Grad-CAM",
    description: "Inspect temporal focus and top activating leads",
    status: "active",
  },
  {
    title: "Review Report",
    description: "Review findings, add optional notes, export summary",
    status: "active",
  },
  {
    title: "AES-256-GCM",
    description: "Encrypt report with 96-bit nonce and AAD metadata",
    status: "active",
  },
  {
    title: "Receiver Verify",
    description: "Authenticate, decrypt, and check freshness/replay",
    status: "active",
  },
];

export default function OverviewView({
  backendHealth,
  backendMetadata,
  demoRecords,
  demoError,
  onRetryInit,
  onNavigate,
}) {
  const isOnline = backendHealth?.status === "ok";

  return (
    <div>
      <PageHeader
        eyebrow="Dashboard · Research Prototype"
        title="An Explainable Deep Learning Framework for ECG-Based Cardiovascular Disease Detection with Secure Encrypted Medical Data Transmission"
        description="A doctor-facing research prototype demonstrating calibrated 12-lead ECG classification, 1D Grad-CAM explainability, and authenticated AES-256-GCM report transmission."
        actions={
          <>
            <button className="btn btn-teal" onClick={() => onNavigate("analysis")}>
              <Activity size={15} />
              Start ECG Analysis
              <ArrowRight size={14} />
            </button>
            <button className="btn btn-blue" onClick={() => onNavigate("secure-reports")}>
              <Lock size={15} />
              Secure Transmission
            </button>
            <button className="btn btn-outline" onClick={() => onNavigate("system")}>
              <BookOpen size={15} />
              System &amp; Research
            </button>
          </>
        }
      />

      {!isOnline && backendHealth?.status === "offline" && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend API Unavailable"
            description="Cannot reach the FastAPI server. Live inference, Grad-CAM explainability, and encrypted report verification require an active backend connection."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {demoError && isOnline && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Failed to Load Validation Demo Records"
            description={demoError}
            onRetry={onRetryInit}
          />
        </div>
      )}

      {/* Verified Repository Metrics */}
      <div className="metrics-grid-4">
        <MetricCard
          label="PTB-XL Dataset (v1.0.3)"
          value="21,799"
          caption="18,869 patients · 100 Hz · 12 leads (10s)"
          icon={Database}
        />
        <MetricCard
          label="Baseline 1D CNN (Fold 9)"
          value="0.9295"
          caption="Val Macro-AUC · 186,693 trainable params"
          icon={BrainCircuit}
        />
        <MetricCard
          label="Calibration & Explainability"
          value={`T = ${backendMetadata?.temperature ?? "1.113"}`}
          caption="Calibrated ECE 0.0207 · 1D Grad-CAM (Conv4)"
          icon={Activity}
        />
        <MetricCard
          label="Report Security"
          value="AES-256-GCM"
          caption="500 / 500 synthetic attacks rejected (loopback)"
          icon={ShieldCheck}
        />
      </div>

      {/* End-to-End Doctor Demonstration Workflow */}
      <SectionCard
        title="Guided Demonstration Workflow"
        subtitle="End-to-end flow from sample ECG selection to encrypted receiver verification"
      >
        <WorkflowStepper steps={DOCTOR_WORKFLOW_STEPS} />
      </SectionCard>

      {/* Dataset, Model & Secondary Link to System & Research */}
      <div className="two-col-grid">
        <SectionCard
          title="Research Objective"
          subtitle="Two core contributions evaluated in this prototype"
        >
          <p style={{ margin: "0 0 12px", fontSize: 13.5, color: "var(--text-secondary)", lineHeight: 1.6 }}>
            This prototype demonstrates (1) multi-label cardiovascular disease detection across five
            PTB-XL superclasses (NORM, MI, STTC, CD, HYP) with temporal Grad-CAM explanations, and
            (2) confidential, tamper-evident report transmission using AES-256-GCM with AAD metadata
            binding and replay protection.
          </p>
          <div className="notice-banner warning">
            <div>
              <strong>Research Prototype Notice:</strong> Sample records come from pre-approved
              PTB-XL Fold 9 validation data ({demoRecords.length} loaded). Held-out Fold 10 (2,198
              records) remains strictly frozen. Not a clinically validated diagnostic system.
            </div>
          </div>
        </SectionCard>

        <SectionCard
          title="Active System Configuration"
          subtitle="Live backend status and quick link to full methodology"
          headerRight={
            <button className="btn btn-outline btn-sm" onClick={() => onNavigate("system")}>
              <BookOpen size={13} />
              View Full Specs
            </button>
          }
        >
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Loaded Validation Records</span>
              <span className="kv-val">{isOnline ? `${demoRecords.length} Fold 9 records` : "Unavailable"}</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Active Backend Model</span>
              <span className="kv-val">
                {isOnline ? `${backendHealth.model_name} (${backendHealth.checkpoint_path})` : "Unavailable (backend offline)"}
              </span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Validation Metrics (Fold 9)</span>
              <span className="kv-val">Macro-AUC 0.9295 · Macro-F1 0.7244 · Micro-F1 0.7746</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Backend Compute Device</span>
              <span className="kv-val">{isOnline ? backendHealth.device : "Unavailable"}</span>
            </div>
          </div>
        </SectionCard>
      </div>
    </div>
  );
}
