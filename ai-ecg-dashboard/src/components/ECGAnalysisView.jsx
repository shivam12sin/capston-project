import { useState, useRef } from "react";
import { Sliders, Zap, ArrowRight, Activity, BrainCircuit, Info, Upload, X } from "lucide-react";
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
        title="ECG Analysis"
        description="Inspect 12-lead ECG waveforms, run five-class cardiovascular detection, and review Grad-CAM explanations."
        actions={
          <button className="btn btn-navy" onClick={() => onNavigate("reports")}>
            Review &amp; Prepare Report
            <ArrowRight size={14} />
          </button>
        }
      />

      {!backendOnline && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend Server Offline"
            description="Cannot load ECG records, run AI predictions, or compute Grad-CAM explanations while the backend is unreachable."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {backendOnline && demoLoading && (
        <LoadingState
          title="Loading ECG Records..."
          description="Fetching sample recordings from the backend."
        />
      )}

      {backendOnline && demoError && (
        <ErrorState
          title="Failed to Load Sample Records"
          description={demoError}
          onRetry={onRetryInit}
        />
      )}

      {backendOnline && !demoLoading && !demoError && demoRecords.length === 0 && !uploadedRecord && (
        <EmptyState
          title="No Sample Records Available"
          description="No sample ECG recordings were returned by the backend."
          actionLabel="Retry"
          onAction={onRetryInit}
        />
      )}

      {(demoRecords.length > 0 || uploadedRecord) && (
        <>
          {/* Record Selection & Primary Analysis Controls */}
          <SectionCard>
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", justifyContent: "space-between", gap: 16 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, flex: 1, minWidth: 260 }}>
                <label
                  htmlFor="analysis-record-select"
                  style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}
                >
                  ECG Recording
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
                      Uploaded file: {uploadedRecord.record_id}
                    </option>
                  )}
                  {demoRecords.map((r) => (
                    <option key={r.record_id} value={r.record_id}>
                      {r.record_id} — {r.description}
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
                  Upload JSON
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
                  fontSize: 12.5,
                  color: "var(--text-muted)",
                }}
              >
                <span><strong>Record:</strong> {activeRecord.record_id}</span>
                <span>
                  <strong>Source:</strong>{" "}
                  {activeRecord.ptbxl_ecg_id
                    ? `PTB-XL #${activeRecord.ptbxl_ecg_id}`
                    : activeRecord.description}
                </span>
                <span><strong>Rate:</strong> {activeRecord.sampling_rate_hz} Hz</span>
                <span><strong>Duration:</strong> 10.0s ({activeRecord.num_samples} samples)</span>
              </div>
            )}
          </SectionCard>

          {/* Full-Width 12-Lead ECG Waveform Focus */}
          <SectionCard
            title="12-Lead ECG Waveform"
            subtitle={
              validExplanation
                ? `100 Hz trace with ${validExplanation.target_class} Grad-CAM overlay (Peak at ${validExplanation.peak_activation_time_s}s).`
                : "Digitized 100 Hz 12-lead recording. Switch lead groups or focus on a single lead."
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
                description="Choose a sample ECG recording above to inspect its 12-lead waveform."
              />
            )}
          </SectionCard>

          {/* Two-Column Results: AI Diagnosis | Grad-CAM Explainability */}
          <div className="two-col-grid">
            <SectionCard
              title="AI Prediction Results"
              subtitle="Five-class probabilities, binary threshold (0.50), and dataset labels."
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
                  description="Analyzing 12-lead waveform via POST /predict."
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
                              Prediction: {isPredPos ? "Positive (≥ 0.50)" : "Negative (< 0.50)"}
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
                      <strong>Note:</strong>{" "}
                      {activeRecord?.is_uploaded
                        ? "Uploaded JSON signals have no dataset ground-truth labels."
                        : "Dataset labels reflect PTB-XL annotations, not a confirmed clinical diagnosis."}
                    </div>
                  </div>
                </>
              ) : (
                <EmptyState
                  title="Ready for AI Diagnosis"
                  description="Click 'Analyze ECG' above to run five-class classification for this recording."
                  actionLabel={backendOnline && activeRecord ? "Analyze ECG" : undefined}
                  onAction={backendOnline && activeRecord ? () => runPrediction(applyCalibration) : undefined}
                />
              )}
            </SectionCard>

            {/* Dedicated Grad-CAM Explainability Section */}
            <SectionCard
              title="Grad-CAM Explainability"
              subtitle="Select a target class to highlight influential waveform regions."
              headerRight={
                <button
                  className="btn btn-navy btn-sm"
                  onClick={() => runGradcam(targetClass)}
                  disabled={loadingCam || !backendOnline || !activeRecord}
                >
                  <BrainCircuit size={13} className={loadingCam ? "spin" : ""} />
                  {loadingCam ? "Generating..." : "Generate Grad-CAM"}
                </button>
              }
            >
              <div style={{ marginBottom: 14 }}>
                <span style={{ display: "block", fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 6 }}>
                  Target Class
                </span>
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
              </div>

              {loadingCam ? (
                <LoadingState
                  title="Computing 1D Grad-CAM..."
                  description={`Generating temporal activation map for ${targetClass}.`}
                />
              ) : camError ? (
                <ErrorState
                  title="Grad-CAM Generation Failed"
                  description={camError}
                  onRetry={() => runGradcam(targetClass)}
                />
              ) : validExplanation ? (
                <>
                  <div className="metrics-grid-3" style={{ gridTemplateColumns: "repeat(2, minmax(0, 1fr))", marginBottom: 14 }}>
                    <MetricCard
                      label="Peak Activation"
                      value={`${validExplanation.peak_activation_time_s}s`}
                      caption={
                        peakIndex !== undefined
                          ? `Sample ${peakIndex} of ${validExplanation.heatmap.length}`
                          : "10.0s window"
                      }
                    />
                    <MetricCard
                      label="Top Lead"
                      value={topLead ? `Lead ${topLead.lead}` : "N/A"}
                      caption={
                        topLead
                          ? `Energy: ${topLead.energy_score}`
                          : "Not provided"
                      }
                    />
                  </div>

                  {topLeads.length > 0 && (
                    <div style={{ marginBottom: 14 }}>
                      <span style={{ display: "block", fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 8 }}>
                        Top Activating Leads (±0.5s Window)
                      </span>
                      <div className="lead-rank-list">
                        {topLeads.map((item, idx) => (
                          <div className="lead-rank-row" key={item.lead}>
                            <strong style={{ minWidth: 24, color: "var(--teal-primary)" }}>#{idx + 1}</strong>
                            <strong style={{ minWidth: 60 }}>Lead {item.lead}</strong>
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
                    </div>
                  )}

                  <div className="notice-banner info">
                    <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                    <div>
                      Shaded bands on the 12-lead chart highlight model feature activation for{" "}
                      <strong>{validExplanation.target_class}</strong>. This does not establish
                      clinical causality or prove a diagnosis.
                    </div>
                  </div>
                </>
              ) : (
                <EmptyState
                  title="No Grad-CAM Generated"
                  description={`Select a target class (${targetClass}) and click 'Generate Grad-CAM' to overlay attention on the ECG chart above.`}
                  actionLabel={backendOnline && activeRecord ? `Generate Grad-CAM (${targetClass})` : undefined}
                  onAction={backendOnline && activeRecord ? () => runGradcam(targetClass) : undefined}
                />
              )}
            </SectionCard>
          </div>
        </>
      )}
    </div>
  );
}
