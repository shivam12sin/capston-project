import { useState, useEffect } from "react";
import { RefreshCw, ArrowRight, Info } from "lucide-react";
import { api } from "../services/api";
import RealECGChart from "./RealECGChart";
import PageHeader from "./ui/PageHeader";
import MetricCard from "./ui/MetricCard";
import SectionCard from "./ui/SectionCard";
import { EmptyState, LoadingState, ErrorState } from "./ui/StateFeedback";

const TARGET_CLASSES = [
  { code: "NORM", name: "Normal ECG" },
  { code: "MI", name: "Myocardial Infarction" },
  { code: "STTC", name: "ST/T-wave Change" },
  { code: "CD", name: "Conduction Disturbance" },
  { code: "HYP", name: "Hypertrophy" },
];

export default function ExplainabilityView({
  backendOnline,
  demoRecords = [],
  onRetryInit,
  selectedRecordId,
  setSelectedRecordId,
  targetClass,
  setTargetClass,
  explainResult,
  setExplainResult,
  onNavigate,
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const activeRecord =
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) || null;

  const generateGradcam = async (recId = selectedRecordId, cls = targetClass) => {
    if (!recId || !cls) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.explain({
        record_id: recId,
        target_class: cls,
      });
      setExplainResult(data);
    } catch (err) {
      setExplainResult(null);
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const needsFetch =
      backendOnline &&
      demoRecords.length > 0 &&
      selectedRecordId &&
      (!explainResult ||
        explainResult.record_id !== selectedRecordId ||
        explainResult.target_class !== targetClass);

    if (needsFetch && !loading && !error) {
      generateGradcam(selectedRecordId, targetClass);
    }
  }, [backendOnline, demoRecords, selectedRecordId, targetClass]);

  const topLeads = explainResult?.top_lead_summary?.top_activating_leads || [];
  const topLead = topLeads[0];
  const peakIndex = explainResult?.top_lead_summary?.peak_sample_index;
  const maxEnergy = topLeads.length > 0 ? Math.max(...topLeads.map((l) => l.energy_score), 1e-6) : 1;

  return (
    <div>
      <PageHeader
        eyebrow="Temporal Attribution"
        title="1D Grad-CAM Explainability"
        description="Compute class-specific Conv4 gradient-weighted temporal activation maps over the 1,000-sample ECG trace via POST /explain."
        actions={
          explainResult && (
            <button className="btn btn-blue" onClick={() => onNavigate("secure-reports")}>
              Use in Secure Report
              <ArrowRight size={14} />
            </button>
          )
        }
      />

      {!backendOnline && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend Server Offline"
            description="Grad-CAM computation requires a live FastAPI backend connection."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {backendOnline && demoRecords.length === 0 && (
        <EmptyState
          title="No Validation Records Available"
          description="Load validation records from /records/demo before generating Grad-CAM attributions."
          actionLabel="Retry"
          onAction={onRetryInit}
        />
      )}

      {demoRecords.length > 0 && (
        <>
          <SectionCard>
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", justifyContent: "space-between", gap: 16 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, flex: 1, minWidth: 240 }}>
                <label htmlFor="explain-record-select" style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}>
                  PTB-XL Validation Record
                </label>
                <select
                  id="explain-record-select"
                  className="select-control"
                  value={selectedRecordId}
                  disabled={loading || !backendOnline}
                  onChange={(e) => {
                    const id = e.target.value;
                    setSelectedRecordId(id);
                    setError(null);
                    generateGradcam(id, targetClass);
                  }}
                >
                  {demoRecords.map((r) => (
                    <option key={r.record_id} value={r.record_id}>
                      {r.record_id} — {r.description}
                    </option>
                  ))}
                </select>
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}>
                  Target Diagnostic Class
                </span>
                <div className="segmented-group">
                  {TARGET_CLASSES.map((c) => (
                    <button
                      key={c.code}
                      className={`seg-btn ${targetClass === c.code ? "active" : ""}`}
                      onClick={() => {
                        setTargetClass(c.code);
                        setError(null);
                        if (backendOnline) {
                          generateGradcam(selectedRecordId, c.code);
                        }
                      }}
                      disabled={loading || !backendOnline}
                      title={c.name}
                    >
                      {c.code}
                    </button>
                  ))}
                </div>
              </div>

              <button
                className="btn btn-teal"
                onClick={() => generateGradcam(selectedRecordId, targetClass)}
                disabled={loading || !backendOnline || !selectedRecordId}
              >
                <RefreshCw size={14} className={loading ? "spin" : ""} />
                {loading ? "Computing..." : "Generate Grad-CAM"}
              </button>
            </div>
          </SectionCard>

          {loading && (
            <LoadingState
              title="Computing 1D Grad-CAM Attribution..."
              description={`Backpropagating ${targetClass} logit gradients to Conv4 feature maps.`}
            />
          )}

          {!loading && error && (
            <ErrorState
              title="Grad-CAM Generation Failed"
              description={error}
              onRetry={() => generateGradcam(selectedRecordId, targetClass)}
            />
          )}

          {!loading && !error && !explainResult && (
            <EmptyState
              title="No Grad-CAM Explanation Generated"
              description="Select a record and target class above, then click 'Generate Grad-CAM' to compute temporal attributions."
              actionLabel={backendOnline ? "Generate Grad-CAM" : undefined}
              onAction={backendOnline ? () => generateGradcam(selectedRecordId, targetClass) : undefined}
            />
          )}

          {!loading && !error && explainResult && activeRecord && (
            <>
              <div className="metrics-grid-4">
                <MetricCard
                  label="Explained Target Class"
                  value={explainResult.target_class}
                  caption={TARGET_CLASSES.find((c) => c.code === explainResult.target_class)?.name}
                />
                <MetricCard
                  label="Peak Activation Time"
                  value={`${explainResult.peak_activation_time_s}s`}
                  caption={peakIndex !== undefined ? `Sample index ${peakIndex} of 1,000` : "10.0s window"}
                />
                <MetricCard
                  label="Top Activating Lead"
                  value={topLead ? `Lead ${topLead.lead}` : "Unavailable"}
                  caption={topLead ? `Window energy score: ${topLead.energy_score}` : "Not returned by backend"}
                />
                <MetricCard
                  label="Temporal Resolution"
                  value={`${explainResult.heatmap.length.toLocaleString()} pts`}
                  caption={`${explainResult.sampling_rate_hz} Hz aligned`}
                />
              </div>

              <SectionCard
                title={`Waveform with Temporal Activation Overlay (${explainResult.target_class})`}
                subtitle="Shaded bands highlight time intervals where Conv4 activations most strongly increased the target class logit."
              >
                <RealECGChart
                  waveform={activeRecord.waveform}
                  heatmap={explainResult.heatmap}
                  targetClass={explainResult.target_class}
                  peakTime={explainResult.peak_activation_time_s}
                  recordId={explainResult.record_id}
                />
              </SectionCard>

              <div className="two-col-grid">
                <SectionCard
                  title="Top Activating Leads (±0.5s Peak Window)"
                  subtitle="Normalized signal energy ranked across leads around peak activation."
                >
                  {topLeads.length > 0 ? (
                    <div className="lead-rank-list">
                      {topLeads.map((item, idx) => (
                        <div className="lead-rank-row" key={item.lead}>
                          <strong style={{ minWidth: 26, color: "var(--teal-primary)" }}>#{idx + 1}</strong>
                          <strong style={{ minWidth: 64 }}>Lead {item.lead}</strong>
                          <div className="lead-energy-bar">
                            <div
                              className="lead-energy-fill"
                              style={{ width: `${Math.min(100, (item.energy_score / maxEnergy) * 100)}%` }}
                            />
                          </div>
                          <span style={{ fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>
                            {item.energy_score}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <EmptyState
                      title="No Lead Energy Summary Provided"
                      description="The backend response did not include top_activating_leads for this explanation."
                    />
                  )}
                </SectionCard>

                <SectionCard
                  title="How to Interpret Temporal Grad-CAM"
                  subtitle="Scientific scope and limitations"
                >
                  <div className="notice-banner info" style={{ marginBottom: 12 }}>
                    <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                    <div>
                      <strong>Reading the Heatmap:</strong> Values are normalized to [0.0, 1.0]. Brighter
                      red vertical bands indicate intervals where convolutional layer gradients had the
                      largest positive contribution to the <strong>{explainResult.target_class}</strong> logit.
                    </div>
                  </div>
                  <div className="notice-banner warning">
                    <div>
                      <strong>Non-Causality Notice:</strong> {explainResult.disclaimer} Grad-CAM
                      reflects model feature sensitivity, not clinical causality or diagnostic proof.
                    </div>
                  </div>
                </SectionCard>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
