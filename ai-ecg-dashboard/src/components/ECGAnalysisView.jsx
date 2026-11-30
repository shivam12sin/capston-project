import { useState, useEffect } from "react";
import { RefreshCw, Sliders, Zap, ArrowRight } from "lucide-react";
import { api } from "../services/api";
import RealECGChart from "./RealECGChart";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState, LoadingState, ErrorState } from "./ui/StateFeedback";

const CLASSES = [
  { code: "NORM", name: "Normal ECG", desc: "No diagnostic abnormality annotated in PTB-XL" },
  { code: "MI", name: "Myocardial Infarction", desc: "Ischemic myocardial injury or necrosis patterns" },
  { code: "STTC", name: "ST/T-wave Change", desc: "ST-segment elevation/depression or T-wave changes" },
  { code: "CD", name: "Conduction Disturbance", desc: "Bundle branch block or fascicular conduction delay" },
  { code: "HYP", name: "Hypertrophy", desc: "Ventricular or atrial chamber enlargement" },
];

export default function ECGAnalysisView({
  backendOnline,
  demoRecords = [],
  demoLoading,
  demoError,
  onRetryInit,
  selectedRecordId,
  setSelectedRecordId,
  predictionResult,
  setPredictionResult,
  onNavigate,
}) {
  const [loadingPred, setLoadingPred] = useState(false);
  const [predError, setPredError] = useState(null);
  const [applyCalibration, setApplyCalibration] = useState(true);

  const activeRecord =
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) || null;

  const runPrediction = async (recId, calibrated = applyCalibration) => {
    if (!recId) return;
    setLoadingPred(true);
    setPredError(null);
    try {
      const data = await api.predict({
        record_id: recId,
        apply_calibration: calibrated,
      });
      setPredictionResult(data);
    } catch (err) {
      setPredictionResult(null);
      setPredError(err.message);
    } finally {
      setLoadingPred(false);
    }
  };

  useEffect(() => {
    if (backendOnline && demoRecords.length > 0 && selectedRecordId && !predictionResult && !loadingPred && !predError) {
      runPrediction(selectedRecordId, applyCalibration);
    }
  }, [backendOnline, demoRecords, selectedRecordId]);

  const activeProbs =
    predictionResult &&
    (applyCalibration
      ? predictionResult.calibrated_probabilities
      : predictionResult.raw_probabilities);

  return (
    <div>
      <PageHeader
        eyebrow="Multi-Label Inference"
        title="12-Lead ECG Analysis"
        description="Inspect PTB-XL Fold 9 validation/demo records (100 Hz, 10s) and run calibrated multi-label inference via the FastAPI backend."
        actions={
          predictionResult && (
            <button className="btn btn-teal" onClick={() => onNavigate("explainability")}>
              Inspect Grad-CAM
              <ArrowRight size={14} />
            </button>
          )
        }
      />

      {!backendOnline && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend Server Offline"
            description="Cannot load PTB-XL validation records or run model inference while the FastAPI backend is unreachable."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {backendOnline && demoLoading && (
        <LoadingState title="Loading PTB-XL Validation Records..." description="Fetching /records/demo from FastAPI backend." />
      )}

      {backendOnline && demoError && (
        <ErrorState title="Failed to Load Demo Records" description={demoError} onRetry={onRetryInit} />
      )}

      {backendOnline && !demoLoading && !demoError && demoRecords.length === 0 && (
        <EmptyState
          title="No Validation Demo Records Available"
          description="The /records/demo endpoint returned an empty list."
          actionLabel="Retry"
          onAction={onRetryInit}
        />
      )}

      {demoRecords.length > 0 && (
        <>
          {/* Record Selector Bar */}
          <SectionCard>
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", justifyContent: "space-between", gap: 16 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, flex: 1, minWidth: 260 }}>
                <label htmlFor="analysis-record-select" style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}>
                  PTB-XL Validation / Demo Record (Not a real clinical patient record)
                </label>
                <select
                  id="analysis-record-select"
                  className="select-control"
                  value={selectedRecordId}
                  disabled={loadingPred || !backendOnline}
                  onChange={(e) => {
                    const id = e.target.value;
                    setSelectedRecordId(id);
                    runPrediction(id, applyCalibration);
                  }}
                >
                  {demoRecords.map((r) => (
                    <option key={r.record_id} value={r.record_id}>
                      {r.record_id} (PTB-XL #{r.ptbxl_ecg_id}) — {r.description}
                    </option>
                  ))}
                </select>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <button
                  className="btn btn-teal"
                  onClick={() => runPrediction(selectedRecordId, applyCalibration)}
                  disabled={loadingPred || !backendOnline || !selectedRecordId}
                >
                  <RefreshCw size={14} className={loadingPred ? "spin" : ""} />
                  {loadingPred ? "Running Inference..." : "Run Model Inference"}
                </button>
              </div>
            </div>

            {activeRecord && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 18, marginTop: 14, paddingTop: 12, borderTop: "1px solid var(--border-light)", fontSize: 12, color: "var(--text-muted)" }}>
                <span><strong>Record ID:</strong> {activeRecord.record_id}</span>
                <span><strong>PTB-XL ID:</strong> #{activeRecord.ptbxl_ecg_id}</span>
                <span><strong>Sampling Rate:</strong> {activeRecord.sampling_rate_hz} Hz</span>
                <span><strong>Length:</strong> {activeRecord.num_samples} samples (10.0s)</span>
                <span><strong>Leads:</strong> {activeRecord.leads?.join(", ")}</span>
              </div>
            )}
          </SectionCard>

          <div className="analysis-grid">
            {/* Left: 12-Lead Waveform */}
            <SectionCard
              title="12-Lead ECG Waveform"
              subtitle="Digitized 100 Hz validation trace. Switch lead groups or inspect a single lead."
            >
              {activeRecord ? (
                <RealECGChart
                  waveform={activeRecord.waveform}
                  recordId={activeRecord.record_id}
                />
              ) : (
                <EmptyState title="No Record Selected" description="Choose a validation record above to inspect its 12-lead waveform." />
              )}
            </SectionCard>

            {/* Right: Predictions & Ground Truth Comparison */}
            <SectionCard
              title="Model Predictions & Calibration"
              subtitle="Distinguishes continuous model probability, binary prediction (≥ 0.50), and dataset ground-truth label."
              headerRight={
                <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  {predictionResult?.latency_ms != null && (
                    <span className="status-indicator" style={{ padding: "4px 9px", fontSize: 11.5 }}>
                      <Zap size={12} />
                      {predictionResult.latency_ms} ms
                    </span>
                  )}
                  <button
                    className={`btn btn-sm ${applyCalibration ? "btn-teal" : "btn-outline"}`}
                    onClick={() => {
                      const next = !applyCalibration;
                      setApplyCalibration(next);
                      if (backendOnline && selectedRecordId) {
                        runPrediction(selectedRecordId, next);
                      }
                    }}
                    disabled={loadingPred || !backendOnline}
                    title="Toggle temperature scaling calibration (T = 1.113)"
                  >
                    <Sliders size={12} />
                    {applyCalibration ? "Calibrated (T=1.113)" : "Raw Probabilities"}
                  </button>
                </div>
              }
            >
              {loadingPred ? (
                <LoadingState title="Running Model Inference..." description="Sending record_id to POST /predict." />
              ) : predError ? (
                <ErrorState
                  title="Inference Failed"
                  description={predError}
                  onRetry={() => runPrediction(selectedRecordId, applyCalibration)}
                />
              ) : predictionResult && activeProbs ? (
                <>
                  <div className="class-list">
                    {CLASSES.map(({ code, name, desc }) => {
                      const prob = activeProbs[code] ?? 0;
                      const pct = (prob * 100).toFixed(1);
                      const isPredPos = predictionResult.predictions?.[code] ?? false;
                      const gtVal = activeRecord?.ground_truth?.[code];

                      return (
                        <div className={`class-item ${isPredPos ? "predicted-pos" : ""}`} key={code}>
                          <div className="class-item-header">
                            <div>
                              <div className="class-title-row">
                                <span className="class-code-pill">{code}</span>
                                <span className="class-name">{name}</span>
                              </div>
                              <p className="class-desc">{desc}</p>
                            </div>
                          </div>

                          <div className="prob-row">
                            <div className="prob-track" title="Decision threshold at 0.50">
                              <div
                                className="prob-fill"
                                style={{ width: `${Math.min(100, Math.max(0, prob * 100))}%` }}
                              />
                              <div className="prob-threshold" />
                            </div>
                            <span className="prob-pct">{pct}%</span>
                          </div>

                          <div className="class-badges-row">
                            <span className={`tag-pill ${isPredPos ? "teal" : "neutral"}`}>
                              Binary Prediction: {isPredPos ? "Positive (≥ 0.50)" : "Negative (< 0.50)"}
                            </span>
                            {gtVal !== undefined && (
                              <span className={`tag-pill ${gtVal ? "amber" : "neutral"}`}>
                                Dataset Label: {gtVal ? "Positive" : "Negative"}
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <div className="notice-banner warning" style={{ marginTop: 14 }}>
                    <div>
                      <strong>Interpretation Note:</strong> Dataset ground-truth labels reflect PTB-XL
                      benchmark annotations, not a confirmed clinical diagnosis for an individual patient.
                      This model is a research prototype ({predictionResult.model_name}).
                    </div>
                  </div>
                </>
              ) : (
                <EmptyState
                  title="No Prediction Loaded"
                  description="Click 'Run Model Inference' to obtain calibrated probabilities from POST /predict."
                  actionLabel="Run Model Inference"
                  onAction={() => runPrediction(selectedRecordId, applyCalibration)}
                />
              )}
            </SectionCard>
          </div>
        </>
      )}
    </div>
  );
}
