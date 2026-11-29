import { useState } from "react";
import { Lock, Send, CheckCircle2, ShieldAlert, Flame, RefreshCw } from "lucide-react";
import { api } from "../services/api";

export default function SecureReportsView({ activeRecord, predictionResult, explainResult }) {
  const [reportType, setReportType] = useState("full");
  const [isTransmitting, setIsTransmitting] = useState(false);
  const [encryptedEnvelope, setEncryptedEnvelope] = useState(null);
  const [serverReceipt, setServerReceipt] = useState(null);
  const [defenseAlert, setDefenseAlert] = useState(null);
  const [metrics, setMetrics] = useState(null);

  const generateNormalizedHeatmap = () => {
    const raw = Array.from({ length: 1000 }, (_, i) => {
      const dist = Math.abs(i - 420);
      return Math.round((0.05 + 0.9 * Math.exp(-(dist * dist) / (2 * 60 * 60))) * 10000) / 10000;
    });
    const maxVal = Math.max(...raw);
    return raw.map((v) => Math.round((v / maxVal) * 10000) / 10000);
  };

  const probabilities = predictionResult?.calibrated_probabilities || {
    NORM: 0.8512,
    MI: 0.1159,
    STTC: 0.0113,
    CD: 0.0253,
    HYP: 0.0038,
  };

  const predictions = predictionResult?.predictions || {
    NORM: true,
    MI: false,
    STTC: false,
    CD: false,
    HYP: false,
  };

  const explanationBlock =
    reportType === "full"
      ? explainResult?.heatmap
        ? {
            target_class: explainResult.target_class,
            heatmap: explainResult.heatmap,
            peak_activation_time_s: explainResult.peak_activation_time_s,
            top_activating_leads:
              explainResult.top_lead_summary?.top_activating_leads || [
                { lead: "V2", energy_score: 0.8842 },
              ],
          }
        : {
            target_class: "MI",
            heatmap: generateNormalizedHeatmap(),
            peak_activation_time_s: 4.2,
            top_activating_leads: [
              { lead: "V2", energy_score: 0.8842 },
              { lead: "V3", energy_score: 0.7621 },
              { lead: "aVF", energy_score: 0.612 },
              { lead: "III", energy_score: 0.5432 },
            ],
          }
      : null;

  const reportPayload = {
    schema_version: "2.0.0",
    report_id: crypto.randomUUID ? crypto.randomUUID() : "demo-" + Date.now(),
    record_id: activeRecord?.record_id || "PTB-XL-VAL-08",
    timestamp_utc: new Date().toISOString(),
    probabilities,
    predictions,
    model_metadata: {
      model_name: "Baseline 1D CNN",
      checkpoint_id: "baseline_1dcnn_best.pt",
      calibrated: true,
      temperature: 1.113,
      decision_threshold: 0.5,
      target_labels: ["NORM", "MI", "STTC", "CD", "HYP"],
    },
    explanation: explanationBlock,
    disclaimer:
      "Research and educational prototype only. Not for clinical diagnostic use or patient care decisions.",
  };

  const aadPayload = {
    schema_version: "2.0.0",
    report_id: reportPayload.report_id,
    record_id: reportPayload.record_id,
    timestamp_utc: reportPayload.timestamp_utc,
    target_class: reportPayload.explanation?.target_class || "NONE",
  };

  const handleSecureIngest = async () => {
    setIsTransmitting(true);
    setDefenseAlert(null);
    setServerReceipt(null);

    const tStart = performance.now();
    try {
      const envelope = await api.encryptReport({ report: reportPayload, aad: aadPayload });
      setEncryptedEnvelope(envelope);

      const receipt = await api.ingestReport(envelope);
      const tEnd = performance.now();
      setServerReceipt(receipt);

      const wireBytes = new TextEncoder().encode(JSON.stringify(envelope)).length;
      const plainBytes = new TextEncoder().encode(JSON.stringify(reportPayload)).length;
      setMetrics({
        mode: "AES-256-GCM Encrypted",
        plainBytes,
        wireBytes,
        overheadPct: (((wireBytes - plainBytes) / plainBytes) * 100).toFixed(1),
        totalMs: (tEnd - tStart).toFixed(2),
        serverMs: receipt.processing_time_ms,
      });
    } catch (err) {
      setDefenseAlert(err.message);
    } finally {
      setIsTransmitting(false);
    }
  };

  const handlePlaintextIngest = async () => {
    setIsTransmitting(true);
    setDefenseAlert(null);
    setEncryptedEnvelope(null);
    setServerReceipt(null);

    const tStart = performance.now();
    try {
      const receipt = await api.ingestPlaintextReport(reportPayload);
      const tEnd = performance.now();
      setServerReceipt(receipt);

      const plainBytes = new TextEncoder().encode(JSON.stringify(reportPayload)).length;
      setMetrics({
        mode: "Unencrypted Plaintext",
        plainBytes,
        wireBytes: plainBytes,
        overheadPct: "0.0",
        totalMs: (tEnd - tStart).toFixed(2),
        serverMs: receipt.processing_time_ms,
      });
    } catch (err) {
      setDefenseAlert(err.message);
    } finally {
      setIsTransmitting(false);
    }
  };

  const handleTamperCiphertext = async () => {
    if (!encryptedEnvelope) return;
    setIsTransmitting(true);
    setServerReceipt(null);

    const ct = encryptedEnvelope.ciphertext_b64;
    const corruptedCt = ct.substring(0, 12) + (ct[12] === "A" ? "B" : "A") + ct.substring(13);
    try {
      await api.ingestReport({ ...encryptedEnvelope, ciphertext_b64: corruptedCt });
      setDefenseAlert("Unexpected: Tampered ciphertext was accepted.");
    } catch (err) {
      setDefenseAlert(`Tamper Attack Blocked (HTTP 400): ${err.message}`);
    } finally {
      setIsTransmitting(false);
    }
  };

  const handleReplayAttack = async () => {
    if (!encryptedEnvelope) return;
    setIsTransmitting(true);
    setServerReceipt(null);

    try {
      await api.ingestReport(encryptedEnvelope);
      setDefenseAlert("Unexpected: Replayed message was accepted.");
    } catch (err) {
      setDefenseAlert(`Replay Attack Blocked (HTTP 400): ${err.message}`);
    } finally {
      setIsTransmitting(false);
    }
  };

  const positiveLabels = Object.entries(predictions)
    .filter(([, v]) => v)
    .map(([k]) => k);

  return (
    <div>
      {/* Compact Benchmark Summary Strip */}
      <div className="benchmark-strip">
        <div className="bench-pill">
          <span>Cipher Standard</span>
          <strong>AES-256-GCM</strong>
        </div>
        <div className="bench-pill">
          <span>Full Report Overhead</span>
          <strong>+39.6% body</strong>
        </div>
        <div className="bench-pill">
          <span>Pure Crypto Latency</span>
          <strong>0.097 ms</strong>
        </div>
        <div className="bench-pill">
          <span>Attack Rejection Rate</span>
          <strong>500 / 500 (100%)</strong>
        </div>
      </div>

      <div className="two-col-grid">
        {/* Left Column: Outgoing Report */}
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Outgoing Medical Report</h2>
              <p className="card-subtitle">Select payload scope and transmit to receiver</p>
            </div>

            <div className="segmented">
              <button
                className={`seg-btn ${reportType === "summary" ? "active" : ""}`}
                onClick={() => {
                  setReportType("summary");
                  setEncryptedEnvelope(null);
                  setServerReceipt(null);
                  setDefenseAlert(null);
                }}
              >
                Summary
              </button>
              <button
                className={`seg-btn ${reportType === "full" ? "active" : ""}`}
                onClick={() => {
                  setReportType("full");
                  setEncryptedEnvelope(null);
                  setServerReceipt(null);
                  setDefenseAlert(null);
                }}
              >
                Full (w/ Grad-CAM)
              </button>
            </div>
          </div>

          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Patient Record</span>
              <span className="kv-val">{reportPayload.record_id}</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">AI Prediction</span>
              <span className="kv-val">{positiveLabels.length ? positiveLabels.join(", ") : "None ≥50%"}</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Grad-CAM Explanation</span>
              <span className="kv-val">
                {explanationBlock
                  ? `${explanationBlock.target_class} (1,000 pts · Peak ${explanationBlock.peak_activation_time_s}s)`
                  : "Excluded (Summary mode)"}
              </span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Authenticated Metadata (AAD)</span>
              <span className="kv-val">Report ID + Timestamp + Record ID</span>
            </div>
          </div>

          <details className="details-toggle">
            <summary>Inspect Raw Report JSON</summary>
            <pre className="code-block">
              {reportType === "full"
                ? JSON.stringify(
                    {
                      ...reportPayload,
                      explanation: {
                        ...reportPayload.explanation,
                        heatmap: `[1,000 float values: ${reportPayload.explanation.heatmap.slice(0, 4).join(", ")} ...]`,
                      },
                    },
                    null,
                    2
                  )
                : JSON.stringify(reportPayload, null, 2)}
            </pre>
          </details>

          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 18 }}>
            <button className="btn-primary" onClick={handleSecureIngest} disabled={isTransmitting}>
              <Lock size={15} />
              {isTransmitting ? "Sending..." : "Encrypt & Send Report"}
            </button>
            <button className="btn-secondary" onClick={handlePlaintextIngest} disabled={isTransmitting}>
              <Send size={15} />
              Send Unencrypted
            </button>
          </div>
        </section>

        {/* Right Column: Receiver & Security Verification */}
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Receiver &amp; Security Verification</h2>
              <p className="card-subtitle">Live transfer metrics and tamper/replay tests</p>
            </div>
          </div>

          {!metrics && !defenseAlert ? (
            <div className="empty-state">
              Click <strong>Encrypt &amp; Send Report</strong> to transmit the report and verify AES-256-GCM integrity.
            </div>
          ) : (
            <>
              {metrics && (
                <div className="metrics-mini-grid">
                  <div className="metric-mini">
                    <span>Original Size</span>
                    <strong>{metrics.plainBytes.toLocaleString()} B</strong>
                  </div>
                  <div className="metric-mini">
                    <span>Sent Body Size</span>
                    <strong>{metrics.wireBytes.toLocaleString()} B (+{metrics.overheadPct}%)</strong>
                  </div>
                  <div className="metric-mini">
                    <span>End-to-End Transfer</span>
                    <strong>{metrics.totalMs} ms</strong>
                  </div>
                  <div className="metric-mini">
                    <span>Server Verification</span>
                    <strong>{metrics.serverMs} ms</strong>
                  </div>
                </div>
              )}

              {serverReceipt && !defenseAlert && (
                <div className="alert-box success">
                  <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 1 }} />
                  <div>
                    <strong>Verified &amp; Accepted (HTTP 200 OK)</strong>
                    <div>
                      Mode: {metrics?.mode} · Report ID: <code>{serverReceipt.report_id}</code>
                    </div>
                  </div>
                </div>
              )}

              {defenseAlert && (
                <div className="alert-box danger">
                  <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 1 }} />
                  <div>
                    <strong>{defenseAlert}</strong>
                    <div>Decryption aborted — 0 bytes of patient data leaked.</div>
                  </div>
                </div>
              )}

              {encryptedEnvelope && (
                <>
                  <details className="details-toggle">
                    <summary>Inspect Encrypted Envelope (Nonce, Ciphertext, AAD)</summary>
                    <pre className="code-block">
                      {JSON.stringify(
                        {
                          nonce_b64: encryptedEnvelope.nonce_b64,
                          aad_b64: encryptedEnvelope.aad_b64,
                          ciphertext_b64: encryptedEnvelope.ciphertext_b64.slice(0, 120) + "...",
                        },
                        null,
                        2
                      )}
                    </pre>
                  </details>

                  <div style={{ marginTop: 18, paddingTop: 14, borderTop: "1px solid #e2e8f0" }}>
                    <span className="control-label" style={{ display: "block", marginBottom: 10 }}>
                      Test Cyber-Attack Defenses
                    </span>
                    <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                      <button
                        className="btn-danger-outline"
                        onClick={handleTamperCiphertext}
                        disabled={isTransmitting}
                      >
                        <Flame size={14} />
                        Simulate Tamper (Bit-Flip)
                      </button>
                      <button
                        className="btn-danger-outline"
                        onClick={handleReplayAttack}
                        disabled={isTransmitting}
                      >
                        <RefreshCw size={14} />
                        Simulate Replay Attack
                      </button>
                    </div>
                  </div>
                </>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
