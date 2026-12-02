import {
  Activity,
  FileText,
  ShieldCheck,
  BookOpen,
  ArrowRight,
  ChevronRight,
  Users,
} from "lucide-react";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import StatusIndicator from "./ui/StatusIndicator";
import { EmptyState, ErrorState } from "./ui/StateFeedback";

export default function OverviewView({
  backendHealth,
  backendMetadata,
  demoRecords = [],
  demoError,
  onRetryInit,
  onSelectRecord,
  onNavigate,
}) {
  const isOnline = backendHealth?.status === "ok";

  return (
    <div>
      <PageHeader
        title="ECG Analysis Workspace"
        description="Analyze ECG recordings, review AI explanations, and securely share reports."
        actions={
          <>
            <button className="btn btn-primary" onClick={() => onNavigate("patients")}>
              <Users size={15} />
              Patients &amp; Clinical Workflow
            </button>
            <button className="btn btn-teal" onClick={() => onNavigate("analysis")}>
              <Activity size={15} />
              New ECG Analysis
            </button>
            <button className="btn btn-outline" onClick={() => onNavigate("reports")}>
              <FileText size={15} />
              View Reports
            </button>
          </>
        }
      />

      {!isOnline && backendHealth?.status === "offline" && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend API Unavailable"
            description="Connect the FastAPI backend to load ECG records, run AI predictions, generate Grad-CAM explanations, and share encrypted reports."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {/* 1. Start New Analysis */}
      <div className="hero-action-card">
        <div>
          <h2 style={{ margin: "0 0 4px", fontSize: 17, fontWeight: 700, color: "var(--navy-primary)" }}>
            Start New Analysis
          </h2>
          <p style={{ margin: 0, fontSize: 13.5, color: "var(--text-secondary)", maxWidth: 640, lineHeight: 1.5 }}>
            Select a 12-lead ECG recording (or upload a compatible JSON signal) to run five-class
            cardiovascular detection, inspect 1D Grad-CAM explanations, and prepare a report for
            secure sharing.
          </p>
        </div>

        <button className="btn btn-navy" onClick={() => onNavigate("analysis")}>
          Start Analysis
          <ArrowRight size={15} />
        </button>
      </div>

      <div className="workspace-grid">
        {/* 2. Recent / Available ECG Records */}
        <SectionCard
          title="Available Sample ECG Records"
          subtitle="Pre-loaded 100 Hz 12-lead recordings from the backend validation set"
        >
          {demoError ? (
            <ErrorState
              title="Could Not Load Sample Records"
              description={demoError}
              onRetry={onRetryInit}
            />
          ) : demoRecords.length > 0 ? (
            <div className="action-list">
              {demoRecords.map((rec) => (
                <button
                  key={rec.record_id}
                  className="action-row"
                  onClick={() => {
                    onSelectRecord(rec.record_id);
                    onNavigate("analysis");
                  }}
                >
                  <div>
                    <span className="action-row-title">
                      {rec.record_id} — {rec.description}
                    </span>
                    <span className="action-row-sub">
                      {rec.sampling_rate_hz} Hz · {rec.num_samples} samples · 12 leads
                    </span>
                  </div>
                  <ChevronRight size={16} color="var(--text-muted)" />
                </button>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No Sample Records Loaded"
              description={
                isOnline
                  ? "The backend returned zero sample records."
                  : "Sample records will appear once the backend is connected."
              }
              actionLabel={isOnline ? undefined : "Retry Connection"}
              onAction={isOnline ? undefined : onRetryInit}
            />
          )}
        </SectionCard>

        {/* Right Column: Quick Access + Compact System Status */}
        <div>
          {/* 3. Quick Access */}
          <SectionCard
            title="Quick Access"
            subtitle="Jump directly to reporting, sharing, or technical documentation"
          >
            <div className="action-list">
              <button className="action-row" onClick={() => onNavigate("reports")}>
                <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
                  <FileText size={17} color="var(--teal-primary)" />
                  <div>
                    <span className="action-row-title">Reports</span>
                    <span className="action-row-sub">Review findings, add notes, and export</span>
                  </div>
                </div>
                <ChevronRight size={16} color="var(--text-muted)" />
              </button>

              <button className="action-row" onClick={() => onNavigate("secure-reports")}>
                <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
                  <ShieldCheck size={17} color="var(--teal-primary)" />
                  <div>
                    <span className="action-row-title">Secure Sharing</span>
                    <span className="action-row-sub">Encrypt, transmit, and verify reports</span>
                  </div>
                </div>
                <ChevronRight size={16} color="var(--text-muted)" />
              </button>

              <button className="action-row" onClick={() => onNavigate("system")}>
                <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
                  <BookOpen size={17} color="var(--navy-primary)" />
                  <div>
                    <span className="action-row-title">System &amp; Research</span>
                    <span className="action-row-sub">Validation metrics, architecture, and scope</span>
                  </div>
                </div>
                <ChevronRight size={16} color="var(--text-muted)" />
              </button>
            </div>
          </SectionCard>

          {/* 4. Compact System Status */}
          <SectionCard
            title="System Status"
            subtitle="Active service and model configuration"
            headerRight={
              <StatusIndicator
                status={backendHealth?.status}
                device={backendHealth?.device}
                onRetry={onRetryInit}
              />
            }
          >
            <div className="kv-list">
              <div className="kv-row">
                <span className="kv-key">Model</span>
                <span className="kv-val">
                  {isOnline ? backendHealth.model_name : "Unavailable"}
                </span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Calibration</span>
                <span className="kv-val">
                  {backendMetadata?.temperature ? `T = ${backendMetadata.temperature}` : "Unavailable"}
                </span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Compute Device</span>
                <span className="kv-val">{isOnline ? backendHealth.device : "Unavailable"}</span>
              </div>
            </div>
          </SectionCard>
        </div>
      </div>
    </div>
  );
}
