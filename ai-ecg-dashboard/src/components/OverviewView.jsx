import {
  Activity,
  BrainCircuit,
  Database,
  ShieldCheck,
  ArrowRight,
  Lock,
} from "lucide-react";
import PageHeader from "./ui/PageHeader";
import MetricCard from "./ui/MetricCard";
import SectionCard from "./ui/SectionCard";
import WorkflowStepper from "./ui/WorkflowStepper";
import { ErrorState } from "./ui/StateFeedback";

const ARCHITECTURE_STEPS = [
  {
    title: "12-Lead Signal",
    description: "PTB-XL 100 Hz (12 × 1,000 samples, 10s)",
    status: "active",
  },
  {
    title: "Preprocessing",
    description: "Channel-wise z-score via Folds 1–8 norm_stats",
    status: "active",
  },
  {
    title: "Baseline 1D CNN",
    description: "Multi-label logits + Temperature scaling (T=1.113)",
    status: "active",
  },
  {
    title: "1D Grad-CAM",
    description: "Conv4 class-specific temporal attribution",
    status: "active",
  },
  {
    title: "AES-256-GCM",
    description: "96-bit fresh nonce + AAD metadata binding",
    status: "active",
  },
  {
    title: "Receiver Verify",
    description: "AEAD tag, schema, freshness & replay check",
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
        eyebrow="Capstone Research Workstation"
        title="An Explainable Deep Learning Framework for ECG-Based Cardiovascular Disease Detection with Secure Encrypted Medical Data Transmission"
        description="A research prototype integrating multi-label 12-lead ECG classification, 1D temporal Grad-CAM attribution, probability calibration, and authenticated AES-256-GCM medical report transmission."
        actions={
          <>
            <button className="btn btn-teal" onClick={() => onNavigate("analysis")}>
              <Activity size={15} />
              Open ECG Analysis
              <ArrowRight size={14} />
            </button>
            <button className="btn btn-blue" onClick={() => onNavigate("secure-reports")}>
              <Lock size={15} />
              Open Secure Reports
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

      {/* Visual Architecture & Workflow Diagram */}
      <SectionCard
        title="End-to-End System Architecture"
        subtitle="Verified data flow from 12-lead ECG waveform input to authenticated receiver ingestion"
      >
        <WorkflowStepper steps={ARCHITECTURE_STEPS} />
      </SectionCard>

      {/* Dataset, Model & Research Objective */}
      <div className="two-col-grid">
        <SectionCard
          title="Research Objective"
          subtitle="Core research question and evaluation scope"
        >
          <p style={{ margin: "0 0 12px", fontSize: 13.5, color: "var(--text-secondary)", lineHeight: 1.6 }}>
            This project evaluates whether structured explainable ECG reports — containing calibrated
            multi-label predictions across five diagnostic superclasses and 1,000-point Grad-CAM
            temporal attributions — can be transmitted confidentially, protected against undetected
            modification or replay, and recovered accurately with measurable latency and payload overhead.
          </p>
          <div className="notice-banner warning">
            <div>
              <strong>Research Prototype Notice:</strong> All waveforms in this interface come from
              pre-approved PTB-XL Fold 9 validation/demo records ({demoRecords.length} loaded). Held-out
              Fold 10 (2,198 records) remains strictly frozen. This tool is not a clinically validated
              diagnostic device.
            </div>
          </div>
        </SectionCard>

        <SectionCard
          title="Dataset & Model Summary"
          subtitle="Verified specifications from experiment artifacts"
        >
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Target Superclasses</span>
              <span className="kv-val">NORM, MI, STTC, CD, HYP</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Patient-Aware Splits</span>
              <span className="kv-val">Folds 1–8 Train (17,418) · Fold 9 Val (2,183)</span>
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
