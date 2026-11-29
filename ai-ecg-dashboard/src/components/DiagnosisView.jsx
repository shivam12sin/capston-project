import { useState, useEffect } from "react";
import { ArrowRight, RefreshCw, Sliders, Zap, AlertCircle } from "lucide-react";
import { api } from "../services/api";
import RealECGChart from "./RealECGChart";

const CONDITIONS = [
  { code: "NORM", name: "Normal Sinus Rhythm" },
  { code: "MI", name: "Myocardial Infarction" },
  { code: "STTC", name: "ST / T-Wave Change" },
  { code: "CD", name: "Conduction Disturbance" },
  { code: "HYP", name: "Hypertrophy" },
];

export default function DiagnosisView({
  demoRecords = [],
  selectedRecordId,
  setSelectedRecordId,
  predictionResult,
  setPredictionResult,
  explainResult,
  setExplainResult,
  onGoToTransmission,
}) {
  const [loadingPred, setLoadingPred] = useState(false);
  const [loadingCam, setLoadingCam] = useState(false);
  const [error, setError] = useState(null);
  const [applyCalibration, setApplyCalibration] = useState(true);
  const [camClass, setCamClass] = useState("OFF"); // "OFF" | "NORM" | "MI" | "STTC" | "CD" | "HYP"

  const activeRecord =
    demoRecords.find(
      (r) => r.record_id === selectedRecordId || String(r.ptbxl_ecg_id) === selectedRecordId
    ) || demoRecords[0];

  const runPrediction = async (recId, calibrated = applyCalibration) => {
    if (!recId) return;
    setLoadingPred(true);
    setError(null);
    try {
      const data = await api.predict({
        record_id: recId,
        apply_calibration: calibrated,
      });
      setPredictionResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingPred(false);
    }
  };

  const runGradcam = async (recId, cls) => {
    if (!recId || cls === "OFF") {
      setExplainResult(null);
      return;
    }
    setLoadingCam(true);
    try {
      const data = await api.explain({
        record_id: recId,
        target_class: cls,
      });
      setExplainResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingCam(false);
    }
  };

  // Run initial prediction once demo records load
  useEffect(() => {
    if (demoRecords.length > 0) {
      const id = selectedRecordId || demoRecords[0].record_id;
      if (id !== selectedRecordId) setSelectedRecordId(id);
      if (!predictionResult) runPrediction(id, applyCalibration);
    }
  }, [demoRecords]);

  // Update Grad-CAM when record or selected camClass changes
  useEffect(() => {
    if (selectedRecordId && camClass !== "OFF") {
      runGradcam(selectedRecordId, camClass);
    } else if (camClass === "OFF") {
      setExplainResult(null);
    }
  }, [selectedRecordId, camClass]);

  const activeProbs = applyCalibration
    ? predictionResult?.calibrated_probabilities
    : predictionResult?.raw_probabilities || predictionResult?.calibrated_probabilities;

  const positiveAI = predictionResult?.predictions
    ? Object.entries(predictionResult.predictions).filter(([, v]) => v).map(([k]) => k)
    : [];
  const positiveTruth = activeRecord?.ground_truth
    ? Object.entries(activeRecord.ground_truth).filter(([, v]) => v).map(([k]) => k)
    : [];

  const topLeads = explainResult?.top_lead_summary?.top_activating_leads
    ?.slice(0, 3)
    .map((l) => l.lead)
    .join(", ");

  return (
    <div>
      {/* Clean Single Control Bar */}
      <div className="control-bar">
        <div className="control-group">
          <span className="control-label">Patient ECG</span>
          <select
            className="select-input"
            value={selectedRecordId}
            disabled={loadingPred}
            onChange={(e) => {
              const id = e.target.value;
              setSelectedRecordId(id);
              runPrediction(id, applyCalibration);
            }}
          >
            {demoRecords.map((r) => (
              <option key={r.record_id} value={r.record_id}>
                {r.record_id} — {r.description}
              </option>
            ))}
          </select>
        </div>

        <div className="control-group">
          <span className="control-label">AI Highlight (Grad-CAM)</span>
          <div className="segmented">
            <button
              className={`seg-btn ${camClass === "OFF" ? "active" : ""}`}
              onClick={() => setCamClass("OFF")}
            >
              Off
            </button>
            {CONDITIONS.map((c) => (
              <button
                key={c.code}
                className={`seg-btn ${camClass === c.code ? "cam-active" : ""}`}
                onClick={() => setCamClass(c.code)}
                title={`Highlight waveform regions for ${c.name}`}
              >
                {c.code}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && (
        <div className="alert-box danger" style={{ marginBottom: 16 }}>
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {/* Main 2-Column Clinical Workstation */}
      <div className="clinical-grid">
        {/* Left: 12-Lead ECG Viewer */}
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">12-Lead Electrocardiogram</h2>
              <p className="card-subtitle">
                {activeRecord?.record_id || "—"} · 100 Hz · 10.0s recording
              </p>
            </div>
            <button
              className="btn-xs"
              onClick={() => runPrediction(selectedRecordId, applyCalibration)}
              disabled={loadingPred}
            >
              <RefreshCw size={12} className={loadingPred ? "spin" : ""} />
              {loadingPred ? "Running..." : "Re-run"}
            </button>
          </div>

          {camClass !== "OFF" && explainResult && (
            <div className="gradcam-strip" style={{ marginBottom: 12 }}>
              <span>
                <strong>Grad-CAM ({camClass}):</strong> Red bands show where the model focused · Peak at{" "}
                <strong>{explainResult.peak_activation_time_s}s</strong>
              </span>
              {topLeads && <span>Top Leads: <strong>{topLeads}</strong></span>}
            </div>
          )}

          {loadingCam && (
            <p className="card-subtitle" style={{ marginBottom: 8 }}>Computing Grad-CAM overlay...</p>
          )}

          <RealECGChart
            waveform={activeRecord?.waveform}
            heatmap={camClass !== "OFF" ? explainResult?.heatmap : null}
            targetClass={camClass !== "OFF" ? camClass : null}
            peakTime={camClass !== "OFF" ? explainResult?.peak_activation_time_s : null}
            recordId={activeRecord?.record_id}
          />
        </section>

        {/* Right: AI Diagnosis Card */}
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Diagnostic Assessment</h2>
              <p className="card-subtitle">Baseline 1D CNN · Threshold 50%</p>
            </div>

            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              {predictionResult?.latency_ms != null && (
                <span className="btn-xs">
                  <Zap size={11} /> {predictionResult.latency_ms} ms
                </span>
              )}
              <button
                className={`btn-xs ${applyCalibration ? "active" : ""}`}
                onClick={() => setApplyCalibration(!applyCalibration)}
                title="Toggle temperature scaling (T = 1.113)"
              >
                <Sliders size={11} />
                {applyCalibration ? "Calibrated" : "Raw"}
              </button>
            </div>
          </div>

          {predictionResult && activeProbs ? (
            <>
              <div className="verdict-row">
                <span>
                  AI: <strong style={{ color: "#0284c7" }}>{positiveAI.length ? positiveAI.join(", ") : "None ≥50%"}</strong>
                </span>
                <span>
                  Ground Truth: <strong>{positiveTruth.length ? positiveTruth.join(", ") : "None"}</strong>
                </span>
              </div>

              <div className="diagnosis-list">
                {CONDITIONS.map(({ code, name }) => {
                  const prob = activeProbs[code] ?? 0;
                  const pct = (prob * 100).toFixed(1);
                  const isPos = predictionResult.predictions[code] ?? false;
                  const isTruth = activeRecord?.ground_truth?.[code] ?? false;

                  return (
                    <div className={`diag-item ${isPos ? "positive" : ""}`} key={code}>
                      <div className="diag-top">
                        <div className="diag-name">
                          <span className="diag-code">{code}</span>
                          <span>{name}</span>
                        </div>
                        <div className="diag-right">
                          {isTruth && <span className="gt-tag">Truth</span>}
                          <span className="diag-pct">{pct}%</span>
                        </div>
                      </div>
                      <div className="bar-track">
                        <div
                          className="bar-fill"
                          style={{ width: `${Math.min(100, Math.max(0, prob * 100))}%` }}
                        />
                        <div className="bar-threshold" title="50% decision threshold" />
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="card-footer-actions">
                <span className="card-subtitle">Fold 9 Validation</span>
                <button className="btn-primary" onClick={onGoToTransmission}>
                  Encrypt &amp; Send Report <ArrowRight size={15} />
                </button>
              </div>
            </>
          ) : (
            <div className="empty-state">Running inference...</div>
          )}
        </section>
      </div>
    </div>
  );
}

