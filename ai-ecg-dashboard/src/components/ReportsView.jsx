import { Printer, Download, ArrowRight, FileText, Info } from "lucide-react";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, ErrorState } from "./ui/StateFeedback";

const CLASS_NAMES = {
  NORM: "Normal ECG",
  MI: "Myocardial Infarction",
  STTC: "ST/T-wave Change",
  CD: "Conduction Disturbance",
  HYP: "Hypertrophy",
};

export default function ReportsView({
  backendOnline,
  activeRecord,
  predictionResult,
  explainResult,
  reportType,
  setReportType,
  doctorNotes,
  setDoctorNotes,
  onRetryInit,
  onNavigate,
}) {
  const hasRecord = Boolean(activeRecord);

  const hasValidPrediction =
    Boolean(predictionResult) &&
    Boolean(activeRecord) &&
    predictionResult.record_id === activeRecord.record_id;

  const hasValidExplanation =
    Boolean(explainResult) &&
    Boolean(activeRecord) &&
    explainResult.record_id === activeRecord.record_id &&
    Array.isArray(explainResult.heatmap) &&
    explainResult.heatmap.length === 1000;

  const canPrepareReport =
    backendOnline &&
    hasRecord &&
    hasValidPrediction &&
    (reportType === "summary" || hasValidExplanation);

  const buildDownloadableSummary = () => ({
    document_type: "ECG Intelligence Research Summary (Not a Clinical Diagnosis)",
    generated_at_utc: new Date().toISOString(),
    report_scope: reportType === "full" ? "full_explainable" : "summary",
    record: {
      record_id: activeRecord.record_id,
      ptbxl_ecg_id: activeRecord.ptbxl_ecg_id,
      sampling_rate_hz: activeRecord.sampling_rate_hz,
      num_samples: activeRecord.num_samples,
      dataset_ground_truth_labels: activeRecord.ground_truth,
    },
    ai_analysis: {
      model_name: predictionResult.model_name,
      decision_threshold: predictionResult.decision_threshold,
      calibrated_probabilities: predictionResult.calibrated_probabilities,
      raw_probabilities: predictionResult.raw_probabilities,
      binary_predictions: predictionResult.predictions,
      inference_latency_ms: predictionResult.latency_ms,
    },
    gradcam_explanation: hasValidExplanation
      ? {
          target_class: explainResult.target_class,
          peak_activation_time_s: explainResult.peak_activation_time_s,
          peak_sample_index: explainResult.top_lead_summary?.peak_sample_index ?? null,
          top_activating_leads: explainResult.top_lead_summary?.top_activating_leads || [],
          heatmap_length: explainResult.heatmap.length,
          heatmap: reportType === "full" ? explainResult.heatmap : undefined,
        }
      : null,
    doctor_review_notes: {
      author: "Reviewing Clinician / Researcher (Manual Entry — Not AI-Generated)",
      note_text: doctorNotes.trim() || null,
      schema_note:
        "Kept separate from the strict ExplainableECGReport v2.0.0 encrypted transmission payload.",
    },
    limitations_and_disclaimer:
      "Research and educational use only. Not intended for clinical diagnosis.",
  });

  const handleDownloadJson = () => {
    if (!canPrepareReport) return;
    const payload = buildDownloadableSummary();
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${activeRecord.record_id}_${reportType}_report.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handlePrint = () => {
    if (!canPrepareReport) return;
    window.print();
  };

  return (
    <div>
      <PageHeader
        title="ECG Reports"
        description="Review structured ECG findings, add optional clinician notes, export a summary, or proceed to encrypted sharing."
        actions={
          <div className="no-print" style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button
              className="btn btn-outline"
              onClick={handlePrint}
              disabled={!canPrepareReport}
              title="Print this report"
            >
              <Printer size={14} />
              Print Summary
            </button>
            <button
              className="btn btn-outline"
              onClick={handleDownloadJson}
              disabled={!canPrepareReport}
              title="Download structured JSON summary"
            >
              <Download size={14} />
              Export JSON
            </button>
            <button
              className="btn btn-teal"
              onClick={() => onNavigate("secure-reports")}
              disabled={!canPrepareReport}
            >
              Proceed to Secure Sharing
              <ArrowRight size={14} />
            </button>
          </div>
        }
      />

      {!backendOnline && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend Server Offline"
            description="Cannot verify live record state or prepare reports while the backend is unreachable."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {backendOnline && !hasRecord && (
        <EmptyState
          title="No ECG Record Selected"
          description="Select an ECG recording in ECG Analysis before reviewing or preparing a report."
          actionLabel="Go to ECG Analysis"
          onAction={() => onNavigate("analysis")}
        />
      )}

      {backendOnline && hasRecord && !hasValidPrediction && (
        <EmptyState
          title="AI Prediction Required"
          description={`No live prediction is available for ${activeRecord.record_id}. Run 'Analyze ECG' first; fabricated results are never substituted.`}
          actionLabel="Go to ECG Analysis"
          onAction={() => onNavigate("analysis")}
        />
      )}

      {backendOnline && hasRecord && hasValidPrediction && (
        <>
          {/* Clean Medical Document Header */}
          <div className="report-document">
            <div className="report-doc-header">
              <div>
                <p className="page-eyebrow" style={{ marginBottom: 2 }}>Structured ECG Report</p>
                <h2 style={{ margin: 0, fontSize: 19, fontWeight: 700, color: "var(--navy-primary)" }}>
                  Record {activeRecord.record_id}
                </h2>
                <p style={{ margin: "3px 0 0", fontSize: 13, color: "var(--text-secondary)" }}>
                  {activeRecord.ptbxl_ecg_id
                    ? `PTB-XL #${activeRecord.ptbxl_ecg_id} · ${activeRecord.description}`
                    : activeRecord.description}
                </p>
              </div>

              <div className="segmented-group no-print">
                <button
                  className={`seg-btn ${reportType === "summary" ? "active" : ""}`}
                  onClick={() => setReportType("summary")}
                >
                  Summary Report
                </button>
                <button
                  className={`seg-btn ${reportType === "full" ? "active" : ""}`}
                  onClick={() => setReportType("full")}
                >
                  Full Explainable Report
                </button>
              </div>
            </div>

            <div className="report-doc-meta">
              <div>
                <span style={{ color: "var(--text-muted)", display: "block", fontSize: 11 }}>Sampling Rate</span>
                <strong>{activeRecord.sampling_rate_hz} Hz ({activeRecord.num_samples} samples)</strong>
              </div>
              <div>
                <span style={{ color: "var(--text-muted)", display: "block", fontSize: 11 }}>Model &amp; Threshold</span>
                <strong>{predictionResult.model_name} (≥ {predictionResult.decision_threshold})</strong>
              </div>
              <div>
                <span style={{ color: "var(--text-muted)", display: "block", fontSize: 11 }}>Report Scope</span>
                <strong>{reportType === "full" ? "Full Explainable (w/ Grad-CAM)" : "Summary Only"}</strong>
              </div>
              <div>
                <span style={{ color: "var(--text-muted)", display: "block", fontSize: 11 }}>Inference Latency</span>
                <strong>{predictionResult.latency_ms} ms</strong>
              </div>
            </div>
          </div>

          {reportType === "full" && !hasValidExplanation && (
            <div style={{ marginBottom: 20 }}>
              <EmptyState
                title="Grad-CAM Explanation Required for Full Explainable Report"
                description={`You selected 'Full Explainable Report' for ${activeRecord.record_id}, but no matching Grad-CAM explanation has been generated yet. Generate Grad-CAM in ECG Analysis, or switch to 'Summary Report' above.`}
                actionLabel="Go to ECG Analysis"
                onAction={() => onNavigate("analysis")}
              />
            </div>
          )}

          {/* Five-Class Diagnostic Results Table */}
          <SectionCard
            title="Five-Class Diagnostic Findings"
            subtitle="Calibrated model probabilities and binary predictions compared against dataset labels."
          >
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Class</th>
                    <th>Condition</th>
                    <th>Model Probability</th>
                    <th>Binary Prediction (≥ 0.50)</th>
                    <th>Dataset Label</th>
                  </tr>
                </thead>
                <tbody>
                  {["NORM", "MI", "STTC", "CD", "HYP"].map((code) => {
                    const prob = predictionResult.calibrated_probabilities?.[code] ?? 0;
                    const isPredPos = predictionResult.predictions?.[code] ?? false;
                    const gt = activeRecord.ground_truth?.[code];
                    return (
                      <tr key={code}>
                        <td><strong>{code}</strong></td>
                        <td>{CLASS_NAMES[code]}</td>
                        <td>{(prob * 100).toFixed(1)}%</td>
                        <td>
                          <span className={`tag-pill ${isPredPos ? "teal" : "neutral"}`}>
                            {isPredPos ? "Positive" : "Negative"}
                          </span>
                        </td>
                        <td>
                          <span className={`tag-pill ${gt ? "amber" : "neutral"}`}>
                            {gt === undefined
                              ? "N/A (Uploaded)"
                              : gt
                              ? "Positive (Dataset)"
                              : "Negative (Dataset)"}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </SectionCard>

          {/* Explainability Summary & Doctor Notes */}
          <div className="two-col-grid">
            <SectionCard
              title="Explainability Summary (1D Grad-CAM)"
              subtitle="Temporal activation summary returned by POST /explain."
            >
              {hasValidExplanation ? (
                <div className="kv-list">
                  <div className="kv-row">
                    <span className="kv-key">Target Class</span>
                    <span className="kv-val">
                      {explainResult.target_class} ({CLASS_NAMES[explainResult.target_class]})
                    </span>
                  </div>
                  <div className="kv-row">
                    <span className="kv-key">Peak Activation Time</span>
                    <span className="kv-val">
                      {explainResult.peak_activation_time_s}s (sample #{explainResult.top_lead_summary?.peak_sample_index ?? "N/A"})
                    </span>
                  </div>
                  <div className="kv-row">
                    <span className="kv-key">Top Activating Leads</span>
                    <span className="kv-val">
                      {(explainResult.top_lead_summary?.top_activating_leads || [])
                        .map((l) => `Lead ${l.lead} (${l.energy_score})`)
                        .join(", ") || "Unavailable"}
                    </span>
                  </div>
                  <div className="kv-row">
                    <span className="kv-key">Heatmap Resolution</span>
                    <span className="kv-val">{explainResult.heatmap.length} samples</span>
                  </div>
                </div>
              ) : (
                <div className="notice-banner info">
                  <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                  <div>
                    No Grad-CAM explanation has been generated for {activeRecord.record_id}. You can
                    proceed with a <strong>Summary Report</strong> or generate Grad-CAM in{" "}
                    <strong>ECG Analysis</strong>.
                  </div>
                </div>
              )}
            </SectionCard>

            <SectionCard
              title="Doctor's Review Notes"
              subtitle="Optional manual notes entered by the reviewing clinician (not AI-generated)."
            >
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <label
                  htmlFor="doctor-review-notes"
                  style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}
                >
                  Doctor's Review Notes (Optional)
                </label>
                <textarea
                  id="doctor-review-notes"
                  rows={5}
                  value={doctorNotes}
                  onChange={(e) => setDoctorNotes(e.target.value)}
                  placeholder="Enter optional clinical observations for the exported summary..."
                  style={{
                    width: "100%",
                    padding: "10px 12px",
                    borderRadius: 8,
                    border: "1px solid var(--border-strong)",
                    fontFamily: "var(--sans)",
                    fontSize: 13,
                    color: "var(--text-primary)",
                    background: "var(--bg-surface)",
                    resize: "vertical",
                  }}
                />
                <div className="notice-banner info" style={{ marginTop: 4 }}>
                  <FileText size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                  <div>
                    Notes are included in your local Print / JSON export and kept separate from the
                    strict <strong>ExplainableECGReport v2.0.0</strong> encrypted payload.
                  </div>
                </div>
              </div>
            </SectionCard>
          </div>
        </>
      )}
    </div>
  );
}
