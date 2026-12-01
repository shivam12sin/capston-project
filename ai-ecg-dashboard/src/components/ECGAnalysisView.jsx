import { useState, useRef } from "react";
import { RefreshCw, Sliders, Zap, ArrowRight, Activity, BrainCircuit, Info, Upload, X } from "lucide-react";
import { api } from "../services/api";
import RealECGChart from "./RealECGChart";
import PageHeader from "./ui/PageHeader";
import MetricCard from "./ui/MetricCard";
import SectionCard from "./ui/SectionCard";
import { EmptyState, LoadingState, ErrorState } from "./ui/StateFeedback";

const CLASSES = [
  { code: "NORM", name: "Normal ECG", desc: "No diagnostic abnormality annotated in PTB-XL" },
  { code: "MI", name: "Myocardial Infarction", desc: "Ischemic myocardial injury or necrosis patterns" },
  { code: "STTC", name: "ST/T-wave Change", desc: "ST-segment elevation/depression or T-wave changes" },
  { code: "CD", name: "Conduction Disturbance", desc: "Bundle branch block or fascicular conduction delay" },
  { code: "HYP", name: "Hypertrophy", desc: "Ventricular or atrial chamber enlargement" },
];

const STANDARD_LEADS = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"];

function parseAndValidateSignalJson(rawText, fileName) {
  let parsed;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    throw new Error(`Invalid JSON syntax in '${fileName}'. Expected a JSON file containing a 12x1000 or 1000x12 signal array.`);
  }

  let candidate = null;
  if (Array.isArray(parsed)) {
    candidate = parsed;
  } else if (parsed && typeof parsed === "object") {
    if (Array.isArray(parsed.waveform)) {
      candidate = parsed.waveform;
    } else if (Array.isArray(parsed.signal)) {
      candidate = parsed.signal;
    }
  }

  if (!Array.isArray(candidate) || candidate.length === 0) {
    throw new Error("JSON must be a 2D array or an object with a 'waveform' or 'signal' 2D array.");
  }

  const rows = candidate.length;
  const is12x1000 = rows === 12 && candidate.every((r) => Array.isArray(r) && r.length === 1000);
  const is1000x12 = rows === 1000 && candidate.every((r) => Array.isArray(r) && r.length === 12);

  if (!is12x1000 && !is1000x12) {
    throw new Error(
      `Invalid signal shape (${rows} rows). Expected shape (12, 1000) or (1000, 12).`
    );
  }

  // Validate finite numeric values and normalize orientation to (12, 1000) for RealECGChart
  let normalized;
  if (is12x1000) {
    for (let c = 0; c < 12; c++) {
      for (let t = 0; t < 1000; t++) {
        const val = candidate[c][t];
        if (typeof val !== "number" || !Number.isFinite(val)) {
          throw new Error(`Non-finite or non-numeric value at lead ${c}, sample ${t}.`);
        }
      }
    }
    normalized = candidate;
  } else {
    normalized = Array.from({ length: 12 }, () => new Array(1000));
    for (let t = 0; t < 1000; t++) {
      for (let c = 0; c < 12; c++) {
        const val = candidate[t][c];
        if (typeof val !== "number" || !Number.isFinite(val)) {
          throw new Error(`Non-finite or non-numeric value at sample ${t}, lead ${c}.`);
        }
        normalized[c][t] = val;
      }
    }
  }

  const cleanBase = fileName.replace(/\.json$/i, "").replace(/[^a-zA-Z0-9_-]/g, "_").slice(0, 24) || "custom";
  return {
    record_id: `UPLOAD-${cleanBase}`,
    ptbxl_ecg_id: null,
    description: `Uploaded JSON ECG (${fileName})`,
    leads: STANDARD_LEADS,
    sampling_rate_hz: 100,
    num_samples: 1000,
    ground_truth: undefined,
    waveform: normalized,
    is_uploaded: true,
  };
}

export default function ECGAnalysisView({
  backendOnline,
  demoRecords = [],
  demoLoading,
  demoError,
  onRetryInit,
  selectedRecordId,
  setSelectedRecordId,
  uploadedRecord,
  onUploadRecord,
  onClearUpload,
  predictionResult,
  setPredictionResult,
  targetClass,
  setTargetClass,
  explainResult,
  setExplainResult,
  onNavigate,
}) {
  const [loadingPred, setLoadingPred] = useState(false);
  const [predError, setPredError] = useState(null);
  const [applyCalibration, setApplyCalibration] = useState(true);

  const [loadingCam, setLoadingCam] = useState(false);
  const [camError, setCamError] = useState(null);
  const [uploadError, setUploadError] = useState(null);
  const fileInputRef = useRef(null);

  const activeRecord =
    uploadedRecord ||
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) ||
    null;

  // Ensure displayed results strictly match the currently active record
  const validPrediction =
    predictionResult && activeRecord && predictionResult.record_id === activeRecord.record_id
      ? predictionResult
      : null;

  const validExplanation =
    explainResult && activeRecord && explainResult.record_id === activeRecord.record_id
      ? explainResult
      : null;

  const handleFileChange = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;

    setUploadError(null);
    setPredError(null);
    setCamError(null);

    try {
      const text = await file.text();
      const parsedRecord = parseAndValidateSignalJson(text, file.name);
      onUploadRecord(parsedRecord);
    } catch (err) {
      setUploadError(err.message);
    }
  };

  const runPrediction = async (calibrated = applyCalibration) => {
    if (!activeRecord) return;
    setLoadingPred(true);
    setPredError(null);
    setCamError(null);
    // Invalidate prior Grad-CAM explanation when generating a new prediction
    setExplainResult(null);

    try {
      const body = activeRecord.is_uploaded
        ? {
            signal: activeRecord.waveform,
            record_id: activeRecord.record_id,
            apply_calibration: calibrated,
          }
        : {
            record_id: activeRecord.record_id,
            apply_calibration: calibrated,
          };
      const data = await api.predict(body);
      setPredictionResult(data);
    } catch (err) {
      setPredictionResult(null);
      setPredError(err.message);
    } finally {
      setLoadingPred(false);
    }
  };

  const runGradcam = async (cls = targetClass) => {
    if (!activeRecord || !cls) return;
    setLoadingCam(true);
    setCamError(null);
    try {
      const body = activeRecord.is_uploaded
        ? {
            signal: activeRecord.waveform,
            record_id: activeRecord.record_id,
            target_class: cls,
          }
        : {
            record_id: activeRecord.record_id,
            target_class: cls,
          };
      const data = await api.explain(body);
      setExplainResult(data);
    } catch (err) {
      setExplainResult(null);
      setCamError(err.message);
    } finally {
      setLoadingCam(false);
    }
  };

  const activeProbs =
    validPrediction &&
    (applyCalibration
      ? validPrediction.calibrated_probabilities
      : validPrediction.raw_probabilities);

  const topLeads = validExplanation?.top_lead_summary?.top_activating_leads || [];
  const topLead = topLeads[0];
  const peakIndex = validExplanation?.top_lead_summary?.peak_sample_index;
  const maxEnergy =
    topLeads.length > 0 ? Math.max(...topLeads.map((l) => l.energy_score), 1e-6) : 1;

  return (
    <div>
      <PageHeader
        eyebrow="Step-by-Step Clinical Workflow"
        title="ECG Analysis &amp; Explainability"
        description="Select a PTB-XL validation sample (or optionally upload a 12-lead JSON signal), run calibrated 5-class AI diagnosis, and inspect 1D Grad-CAM explanations."
      />

      {!backendOnline && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend Server Offline"
            description="Cannot load PTB-XL validation records, run inference, or compute Grad-CAM while the FastAPI backend is unreachable."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {backendOnline && demoLoading && (
        <LoadingState
          title="Loading PTB-XL Validation Records..."
          description="Fetching /records/demo from FastAPI backend."
        />
      )}

      {backendOnline && demoError && (
        <ErrorState
          title="Failed to Load Demo Records"
          description={demoError}
          onRetry={onRetryInit}
        />
      )}

      {backendOnline && !demoLoading && !demoError && demoRecords.length === 0 && !uploadedRecord && (
        <EmptyState
          title="No Validation Demo Records Available"
          description="The /records/demo endpoint returned an empty list."
          actionLabel="Retry"
          onAction={onRetryInit}
        />
      )}

      {(demoRecords.length > 0 || uploadedRecord) && (
        <>
          {/* Step 1 — Select ECG (Sample Primary + Optional JSON Upload) */}
          <SectionCard
            title="Step 1 — Select ECG Sample"
            subtitle="Primary workflow: choose a pre-approved PTB-XL Fold 9 validation record, or optionally upload a (12, 1000) / (1000, 12) JSON waveform."
          >
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", justifyContent: "space-between", gap: 16 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, flex: 1, minWidth: 260 }}>
                <label
                  htmlFor="analysis-record-select"
                  style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}
                >
                  Sample ECG Record
                </label>
                <select
                  id="analysis-record-select"
                  className="select-control"
                  value={uploadedRecord ? "" : selectedRecordId}
                  disabled={loadingPred || loadingCam || !backendOnline}
                  onChange={(e) => {
                    setUploadError(null);
                    setPredError(null);
                    setCamError(null);
                    setSelectedRecordId(e.target.value);
                  }}
                >
                  {uploadedRecord && (
                    <option value="" disabled>
                      Using uploaded file: {uploadedRecord.record_id}
                    </option>
                  )}
                  {demoRecords.map((r) => (
                    <option key={r.record_id} value={r.record_id}>
                      {r.record_id} (PTB-XL #{r.ptbxl_ecg_id}) — {r.description}
                    </option>
                  ))}
                </select>
              </div>

              <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,application/json"
                  onChange={handleFileChange}
                  style={{ display: "none" }}
                  aria-label="Upload ECG JSON file"
                />
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={loadingPred || loadingCam}
                  title="Optional: upload a JSON file with a (12, 1000) or (1000, 12) numeric array"
                >
                  <Upload size={14} />
                  Optional: Upload JSON
                </button>

                {uploadedRecord && (
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={() => {
                      setUploadError(null);
                      setPredError(null);
                      setCamError(null);
                      onClearUpload();
                    }}
                  >
                    <X size={13} />
                    Use Sample ECG
                  </button>
                )}

                <button
                  className="btn btn-teal"
                  onClick={() => runPrediction(applyCalibration)}
                  disabled={loadingPred || !backendOnline || !activeRecord}
                >
                  <Activity size={14} className={loadingPred ? "spin" : ""} />
                  {loadingPred ? "Analyzing ECG..." : "Analyze ECG"}
                </button>
              </div>
            </div>

            {uploadError && (
              <div className="notice-banner danger" style={{ marginTop: 12 }} role="alert">
                <div>
                  <strong>Invalid ECG JSON File:</strong> {uploadError}
                </div>
              </div>
            )}

            {activeRecord && (
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  gap: 18,
                  marginTop: 14,
                  paddingTop: 12,
                  borderTop: "1px solid var(--border-light)",
                  fontSize: 12,
                  color: "var(--text-muted)",
                }}
              >
                <span><strong>Record ID:</strong> {activeRecord.record_id}</span>
                <span>
                  <strong>Source:</strong>{" "}
                  {activeRecord.ptbxl_ecg_id
                    ? `PTB-XL #${activeRecord.ptbxl_ecg_id} (Fold 9)`
                    : activeRecord.description}
                </span>
                <span><strong>Sampling Rate:</strong> {activeRecord.sampling_rate_hz} Hz</span>
                <span><strong>Length:</strong> {activeRecord.num_samples} samples (10.0s)</span>
                <span><strong>Leads:</strong> {activeRecord.leads?.join(", ")}</span>
              </div>
            )}
          </SectionCard>

          {/* Step 2 — AI Diagnosis & 12-Lead Waveform */}
          <div className="analysis-grid">
            <SectionCard
              title="12-Lead ECG Waveform"
              subtitle={
                validExplanation
                  ? `Showing 100 Hz trace with ${validExplanation.target_class} Grad-CAM overlay (Peak: ${validExplanation.peak_activation_time_s}s).`
                  : "Digitized 100 Hz trace. Generate Grad-CAM in Step 3 to overlay model attention."
              }
            >
              {activeRecord ? (
                <RealECGChart
                  waveform={activeRecord.waveform}
                  heatmap={validExplanation ? validExplanation.heatmap : null}
                  targetClass={validExplanation ? validExplanation.target_class : null}
                  peakTime={validExplanation ? validExplanation.peak_activation_time_s : null}
                  recordId={activeRecord.record_id}
                />
              ) : (
                <EmptyState
                  title="No Record Selected"
                  description="Choose a validation record in Step 1 to inspect its 12-lead waveform."
                />
              )}
            </SectionCard>

            <SectionCard
              title="Step 2 — AI Diagnosis"
              subtitle="Distinguishes model probability, binary prediction (≥ 0.50), and dataset ground-truth label."
              headerRight={
                <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                  {validPrediction?.latency_ms != null && (
                    <span className="status-indicator" style={{ padding: "4px 9px", fontSize: 11.5 }}>
                      <Zap size={12} />
                      {validPrediction.latency_ms} ms
                    </span>
                  )}
                  <button
                    className={`btn btn-sm ${applyCalibration ? "btn-teal" : "btn-outline"}`}
                    onClick={() => {
                      const next = !applyCalibration;
                      setApplyCalibration(next);
                      if (backendOnline && activeRecord && validPrediction) {
                        runPrediction(next);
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
                <LoadingState
                  title="Running AI Diagnosis..."
                  description="Sending request to POST /predict."
                />
              ) : predError ? (
                <ErrorState
                  title="Prediction Failed"
                  description={predError}
                  onRetry={() => runPrediction(applyCalibration)}
                />
              ) : validPrediction && activeProbs ? (
                <>
                  <div className="class-list">
                    {CLASSES.map(({ code, name, desc }) => {
                      const prob = activeProbs[code] ?? 0;
                      const pct = (prob * 100).toFixed(1);
                      const isPredPos = validPrediction.predictions?.[code] ?? false;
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
                      <strong>Interpretation Note:</strong>{" "}
                      {activeRecord?.is_uploaded
                        ? "Uploaded JSON signals have no dataset ground-truth labels."
                        : "Dataset ground-truth labels reflect PTB-XL benchmark annotations, not a confirmed clinical diagnosis."}{" "}
                      Model: {validPrediction.model_name}.
                    </div>
                  </div>
                </>
              ) : (
                <EmptyState
                  title="Ready for AI Diagnosis"
                  description="Click 'Analyze ECG' in Step 1 (or below) to run POST /predict for the active record."
                  actionLabel={backendOnline && activeRecord ? "Analyze ECG" : undefined}
                  onAction={backendOnline && activeRecord ? () => runPrediction(applyCalibration) : undefined}
                />
              )}
            </SectionCard>
          </div>

          {/* Step 3 — Explainability (1D Grad-CAM) */}
          <SectionCard
            title="Step 3 — Explainability (1D Grad-CAM)"
            subtitle="Select a diagnostic target class and compute Conv4 gradient-weighted temporal activation over the 12-lead ECG."
            headerRight={
              <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
                <div className="segmented-group" role="group" aria-label="Target class for Grad-CAM">
                  {CLASSES.map((c) => (
                    <button
                      key={c.code}
                      className={`seg-btn ${targetClass === c.code ? "active" : ""}`}
                      onClick={() => {
                        setTargetClass(c.code);
                        setCamError(null);
                      }}
                      disabled={loadingCam || !backendOnline}
                      title={c.name}
                    >
                      {c.code}
                    </button>
                  ))}
                </div>

                <button
                  className="btn btn-blue"
                  onClick={() => runGradcam(targetClass)}
                  disabled={loadingCam || !backendOnline || !activeRecord}
                >
                  <BrainCircuit size={14} className={loadingCam ? "spin" : ""} />
                  {loadingCam ? "Generating Grad-CAM..." : "Generate Grad-CAM"}
                </button>
              </div>
            }
          >
            {loadingCam ? (
              <LoadingState
                title="Computing 1D Grad-CAM Attribution..."
                description={`Backpropagating ${targetClass} logit gradients to Conv4 feature maps via POST /explain.`}
              />
            ) : camError ? (
              <ErrorState
                title="Grad-CAM Generation Failed"
                description={camError}
                onRetry={() => runGradcam(targetClass)}
              />
            ) : validExplanation ? (
              <>
                <div className="metrics-grid-3">
                  <MetricCard
                    label="Explained Target Class"
                    value={validExplanation.target_class}
                    caption={CLASSES.find((c) => c.code === validExplanation.target_class)?.name}
                  />
                  <MetricCard
                    label="Peak Activation Time"
                    value={`${validExplanation.peak_activation_time_s}s`}
                    caption={
                      peakIndex !== undefined
                        ? `Sample index ${peakIndex} of ${validExplanation.heatmap.length}`
                        : "10.0s window"
                    }
                  />
                  <MetricCard
                    label="Top Activating Lead"
                    value={topLead ? `Lead ${topLead.lead}` : "Unavailable"}
                    caption={
                      topLead
                        ? `Window energy score: ${topLead.energy_score}`
                        : "Not returned by backend"
                    }
                  />
                </div>

                <div className="two-col-grid">
                  <div>
                    <h3 style={{ margin: "0 0 10px", fontSize: 13.5, color: "var(--text-primary)" }}>
                      Top Activating Leads (±0.5s Peak Window)
                    </h3>
                    {topLeads.length > 0 ? (
                      <div className="lead-rank-list">
                        {topLeads.map((item, idx) => (
                          <div className="lead-rank-row" key={item.lead}>
                            <strong style={{ minWidth: 26, color: "var(--teal-primary)" }}>#{idx + 1}</strong>
                            <strong style={{ minWidth: 64 }}>Lead {item.lead}</strong>
                            <div className="lead-energy-bar">
                              <div
                                className="lead-energy-fill"
                                style={{
                                  width: `${Math.min(100, (item.energy_score / maxEnergy) * 100)}%`,
                                }}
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
                        title="No Lead Energy Summary"
                        description="Backend did not return top_activating_leads."
                      />
                    )}
                  </div>

                  <div>
                    <h3 style={{ margin: "0 0 10px", fontSize: 13.5, color: "var(--text-primary)" }}>
                      How to Interpret Grad-CAM
                    </h3>
                    <div className="notice-banner info" style={{ marginBottom: 10 }}>
                      <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                      <div>
                        Red shaded bands on the 12-lead ECG chart above show where Conv4 activations
                        most strongly increased the <strong>{validExplanation.target_class}</strong> logit.
                      </div>
                    </div>
                    <div className="notice-banner warning">
                      <div>
                        <strong>Non-Causality Notice:</strong> Grad-CAM indicates model feature activation
                        sensitivity and is <strong>not</strong> proof of clinical causality or medical diagnosis.
                      </div>
                    </div>
                  </div>
                </div>
              </>
            ) : (
              <EmptyState
                title="No Grad-CAM Explanation Generated"
                description={`Select a target class (${targetClass} selected) and click 'Generate Grad-CAM' to overlay the actual heatmap on the 12-lead ECG above.`}
                actionLabel={backendOnline && activeRecord ? `Generate Grad-CAM (${targetClass})` : undefined}
                onAction={backendOnline && activeRecord ? () => runGradcam(targetClass) : undefined}
              />
            )}
          </SectionCard>

          {/* Step 4 — Continue to Reports */}
          <SectionCard
            title="Step 4 — Continue"
            subtitle="Proceed to review the analysis, add optional doctor notes, and prepare a report for encrypted transmission."
            headerRight={
              <button className="btn btn-teal" onClick={() => onNavigate("reports")}>
                <RefreshCw size={0} style={{ display: "none" }} />
                Review &amp; Prepare Report
                <ArrowRight size={14} />
              </button>
            }
          >
            <p style={{ margin: 0, fontSize: 13, color: "var(--text-secondary)" }}>
              {validPrediction && validExplanation
                ? `Ready: Live prediction and ${validExplanation.target_class} Grad-CAM explanation for ${activeRecord?.record_id} will carry over to Reports.`
                : validPrediction
                ? `Live prediction for ${activeRecord?.record_id} is ready. You can generate a Grad-CAM explanation in Step 3 or proceed to Reports for a Summary report.`
                : "Run AI Diagnosis in Step 2 before preparing a report."}
            </p>
          </SectionCard>
        </>
      )}
    </div>
  );
}
