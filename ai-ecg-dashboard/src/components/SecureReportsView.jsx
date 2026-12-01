import { useState } from "react";
import {
  Lock,
  Unlock,
  Send,
  CheckCircle2,
  ShieldAlert,
  Flame,
  RefreshCw,
  Info,
  AlertTriangle,
} from "lucide-react";
import { api } from "../services/api";
import PageHeader from "./ui/PageHeader";
import MetricCard from "./ui/MetricCard";
import SectionCard from "./ui/SectionCard";
import WorkflowStepper from "./ui/WorkflowStepper";
import { EmptyState, ErrorState } from "./ui/StateFeedback";

function createReportPayload({ activeRecord, predictionResult, explainResult, reportType, isPreview }) {
  const reportId = isPreview
    ? "<generated-on-transmit>"
    : crypto.randomUUID
    ? crypto.randomUUID()
    : `rep-${Date.now()}`;
  const timestampUtc = isPreview ? "<utc-timestamp-on-transmit>" : new Date().toISOString();

  const explanation =
    reportType === "full"
      ? {
          target_class: explainResult.target_class,
          heatmap: explainResult.heatmap,
          peak_activation_time_s: explainResult.peak_activation_time_s,
          top_activating_leads: explainResult.top_lead_summary?.top_activating_leads || [],
        }
      : null;

  return {
    schema_version: "2.0.0",
    report_id: reportId,
    record_id: activeRecord.record_id,
    timestamp_utc: timestampUtc,
    probabilities: predictionResult.calibrated_probabilities,
    predictions: predictionResult.predictions,
    model_metadata: {
      model_name: predictionResult.model_name,
      checkpoint_id: "baseline_1dcnn_best.pt",
      calibrated: true,
      temperature: 1.113,
      decision_threshold: predictionResult.decision_threshold,
      target_labels: ["NORM", "MI", "STTC", "CD", "HYP"],
    },
    explanation,
    disclaimer:
      "Research and educational prototype only. Not for clinical diagnostic use or patient care decisions.",
  };
}

function createAadPayload(reportPayload) {
  return {
    schema_version: reportPayload.schema_version,
    report_id: reportPayload.report_id,
    record_id: reportPayload.record_id,
    target_class: reportPayload.explanation?.target_class || "NONE",
    timestamp_utc: reportPayload.timestamp_utc,
  };
}

async function executeEncryptedTransfer(reportPayload, aadPayload) {
  const tStart = performance.now();
  const tEnc0 = performance.now();
  const envelope = await api.encryptReport({ report: reportPayload, aad: aadPayload });
  const tEnc1 = performance.now();
  const receipt = await api.ingestReport(envelope);
  const tEnd = performance.now();

  const plainBytes = new TextEncoder().encode(JSON.stringify(reportPayload)).length;
  const appBodyBytes = new TextEncoder().encode(JSON.stringify(envelope)).length;

  return {
    envelope,
    receipt,
    metrics: {
      mode: "AES-256-GCM Encrypted",
      plainBytes,
      appBodyBytes,
      overheadPct: (((appBodyBytes - plainBytes) / plainBytes) * 100).toFixed(1),
      encryptRoundtripMs: (tEnc1 - tEnc0).toFixed(2),
      totalRoundtripMs: (tEnd - tStart).toFixed(2),
      serverProcMs: receipt.processing_time_ms,
    },
  };
}

async function executePlaintextTransfer(reportPayload) {
  const tStart = performance.now();
  const receipt = await api.ingestPlaintextReport(reportPayload);
  const tEnd = performance.now();

  const plainBytes = new TextEncoder().encode(JSON.stringify(reportPayload)).length;
  return {
    receipt,
    metrics: {
      mode: "Unencrypted Plaintext Baseline",
      plainBytes,
      appBodyBytes: plainBytes,
      overheadPct: "0.0",
      encryptRoundtripMs: "0.00",
      totalRoundtripMs: (tEnd - tStart).toFixed(2),
      serverProcMs: receipt.processing_time_ms,
    },
  };
}

export default function SecureReportsView({
  backendOnline,
  activeRecord,
  predictionResult,
  explainResult,
  reportType: propReportType,
  setReportType: propSetReportType,
  onRetryInit,
  onNavigate,
}) {
  const [localReportType, setLocalReportType] = useState("full"); // "summary" | "full"
  const reportType = propReportType || localReportType;
  const setReportType = propSetReportType || setLocalReportType;

  const [isTransmitting, setIsTransmitting] = useState(false);
  const [encryptedEnvelope, setEncryptedEnvelope] = useState(null);
  const [serverReceipt, setServerReceipt] = useState(null);
  const [transmissionError, setTransmissionError] = useState(null);
  const [attackResult, setAttackResult] = useState(null);
  const [liveMetrics, setLiveMetrics] = useState(null);
  const [lastMode, setLastMode] = useState(null); // "encrypted" | "plaintext" | "tampered" | "replay" | "invalid"

  const [isDecrypting, setIsDecrypting] = useState(false);
  const [decryptedReport, setDecryptedReport] = useState(null);
  const [decryptError, setDecryptError] = useState(null);

  // Verify live data availability — NEVER fabricate predictions or heatmaps
  const hasMatchingPrediction =
    Boolean(predictionResult) &&
    Boolean(activeRecord) &&
    predictionResult.record_id === activeRecord.record_id;

  const hasMatchingExplanation =
    Boolean(explainResult) &&
    Boolean(activeRecord) &&
    explainResult.record_id === activeRecord.record_id &&
    Array.isArray(explainResult.heatmap) &&
    explainResult.heatmap.length === 1000;

  const canTransmitSummary = backendOnline && hasMatchingPrediction;
  const canTransmitFull = backendOnline && hasMatchingPrediction && hasMatchingExplanation;
  const canTransmit = reportType === "full" ? canTransmitFull : canTransmitSummary;

  const clearTransientResults = () => {
    setEncryptedEnvelope(null);
    setServerReceipt(null);
    setTransmissionError(null);
    setAttackResult(null);
    setLiveMetrics(null);
    setLastMode(null);
    setDecryptedReport(null);
    setDecryptError(null);
  };

  const handleEncryptedTransmission = async () => {
    if (!canTransmit) return;
    setIsTransmitting(true);
    clearTransientResults();
    setLastMode("encrypted");

    const reportPayload = createReportPayload({
      activeRecord,
      predictionResult,
      explainResult,
      reportType,
      isPreview: false,
    });
    const aadPayload = createAadPayload(reportPayload);

    try {
      const { envelope, receipt, metrics } = await executeEncryptedTransfer(
        reportPayload,
        aadPayload
      );
      setEncryptedEnvelope(envelope);
      // Only set receipt after confirmed HTTP 200 response
      setServerReceipt(receipt);
      setLiveMetrics(metrics);
    } catch (err) {
      setTransmissionError(err.message);
    } finally {
      setIsTransmitting(false);
    }
  };

  const handlePlaintextTransmission = async () => {
    if (!canTransmit) return;
    setIsTransmitting(true);
    clearTransientResults();
    setLastMode("plaintext");

    const reportPayload = createReportPayload({
      activeRecord,
      predictionResult,
      explainResult,
      reportType,
      isPreview: false,
    });

    try {
      const { receipt, metrics } = await executePlaintextTransfer(reportPayload);
      setServerReceipt(receipt);
      setLiveMetrics(metrics);
    } catch (err) {
      setTransmissionError(err.message);
    } finally {
      setIsTransmitting(false);
    }
  };

  const handleDecryptAndInspect = async () => {
    if (!encryptedEnvelope || !backendOnline) return;
    setIsDecrypting(true);
    setDecryptError(null);
    setDecryptedReport(null);

    try {
      const res = await api.decryptReport({
        nonce_b64: encryptedEnvelope.nonce_b64,
        ciphertext_b64: encryptedEnvelope.ciphertext_b64,
        aad_b64: encryptedEnvelope.aad_b64 || "",
      });
      setDecryptedReport(res.report);
    } catch (err) {
      setDecryptError(err.message);
    } finally {
      setIsDecrypting(false);
    }
  };

  const handleTamperAttack = async () => {
    if (!encryptedEnvelope) return;
    setIsTransmitting(true);
    setAttackResult(null);
    setTransmissionError(null);
    setLastMode("tampered");

    const ct = encryptedEnvelope.ciphertext_b64;
    const flipped = ct[12] === "A" ? "B" : "A";
    const tamperedEnvelope = {
      ...encryptedEnvelope,
      ciphertext_b64: ct.substring(0, 12) + flipped + ct.substring(13),
    };

    try {
      await api.ingestReport(tamperedEnvelope);
      setAttackResult({
        blocked: false,
        title: "Unexpected Acceptance",
        detail: "Tampered envelope was accepted by receiver.",
      });
    } catch (err) {
      setAttackResult({
        blocked: true,
        title: "Ciphertext Tampering Rejected by Receiver",
        detail: err.message,
      });
    } finally {
      setIsTransmitting(false);
    }
  };

  const handleReplayAttack = async () => {
    if (!encryptedEnvelope) return;
    setIsTransmitting(true);
    setAttackResult(null);
    setTransmissionError(null);
    setLastMode("replay");

    try {
      await api.ingestReport(encryptedEnvelope);
      setAttackResult({
        blocked: false,
        title: "Unexpected Acceptance",
        detail: "Replayed envelope was accepted by receiver.",
      });
    } catch (err) {
      setAttackResult({
        blocked: true,
        title: "Replay Attack Rejected by Receiver",
        detail: err.message,
      });
    } finally {
      setIsTransmitting(false);
    }
  };

  const handleInvalidEnvelopeAttack = async () => {
    if (!encryptedEnvelope) return;
    setIsTransmitting(true);
    setAttackResult(null);
    setTransmissionError(null);
    setLastMode("invalid");

    const invalidEnvelope = {
      ...encryptedEnvelope,
      nonce_b64: "c2hvcnQ=", // 5 bytes instead of required 12-byte 96-bit nonce
    };

    try {
      await api.ingestReport(invalidEnvelope);
      setAttackResult({
        blocked: false,
        title: "Unexpected Acceptance",
        detail: "Malformed/invalid envelope was accepted by receiver.",
      });
    } catch (err) {
      setAttackResult({
        blocked: true,
        title: "Invalid Envelope Rejected by Receiver",
        detail: err.message,
      });
    } finally {
      setIsTransmitting(false);
    }
  };

  // Visual 6-step pipeline state derived strictly from confirmed server states
  const pipelineSteps = [
    {
      title: "Prepare Report",
      description: "Live prediction & Grad-CAM schema v2.0.0",
      status: canTransmit ? "done" : "active",
      statusLabel: canTransmit ? "Ready" : "Pending",
    },
    {
      title: "AES-256-GCM Encrypt",
      description: "Server key + 96-bit nonce + AAD",
      status: encryptedEnvelope ? "done" : "",
      statusLabel: encryptedEnvelope ? "Encrypted" : lastMode === "plaintext" ? "Skipped" : undefined,
    },
    {
      title: "Transmit Envelope",
      description: "HTTP POST over local loopback",
      status: encryptedEnvelope || serverReceipt ? "done" : "",
    },
    {
      title: "Auth & Decrypt",
      description: "128-bit AEAD tag check",
      status:
        (lastMode === "tampered" || lastMode === "invalid") && attackResult?.blocked
          ? "failed"
          : decryptedReport || serverReceipt?.verification?.cryptographic_auth
          ? "done"
          : "",
      statusLabel:
        lastMode === "tampered" && attackResult?.blocked
          ? "Tag Rejected"
          : lastMode === "invalid" && attackResult?.blocked
          ? "Invalid Envelope"
          : decryptedReport
          ? "Decrypted"
          : undefined,
    },
    {
      title: "Semantic & Replay",
      description: "AAD match + 300s freshness + cache",
      status:
        lastMode === "replay" && attackResult?.blocked
          ? "failed"
          : serverReceipt?.verification?.freshness_verified
          ? "done"
          : "",
      statusLabel:
        lastMode === "replay" && attackResult?.blocked ? "Replay Blocked" : undefined,
    },
    {
      title: "Receiver Receipt",
      description: "Confirmed HTTP 200 acceptance",
      status: serverReceipt && !attackResult ? "done" : attackResult?.blocked ? "failed" : "",
      statusLabel: serverReceipt && !attackResult ? "Accepted" : undefined,
    },
  ];

  const previewPayload = canTransmit
    ? createReportPayload({
        activeRecord,
        predictionResult,
        explainResult,
        reportType,
        isPreview: true,
      })
    : null;

  return (
    <div>
      <PageHeader
        eyebrow="Cryptographic Transmission Evaluation"
        title="Secure Explainable ECG Reports"
        description="Package live model predictions and Grad-CAM attributions into authenticated AES-256-GCM envelopes, transmit to the receiver, inspect the receipt, and decrypt/verify on the server."
      />

      {!backendOnline && (
        <div style={{ marginBottom: 20 }}>
          <ErrorState
            title="Backend Server Offline"
            description="Encryption, receiver ingestion, decryption, and adversarial verification require an active FastAPI server."
            onRetry={onRetryInit}
          />
        </div>
      )}

      {/* Visual 6-Step Transmission Workflow */}
      <SectionCard
        title="Transmission & Verification Pipeline"
        subtitle="Real-time protocol state derived strictly from confirmed backend responses"
      >
        <WorkflowStepper steps={pipelineSteps} />
      </SectionCard>

      {/* Report Content Configuration */}
      <SectionCard
        title="1. Report Payload Selection"
        subtitle="Requires live model output from ECG Analysis (and live Grad-CAM output for Full Explainable reports)."
        headerRight={
          <div className="segmented-group">
            <button
              className={`seg-btn ${reportType === "summary" ? "active" : ""}`}
              onClick={() => {
                setReportType("summary");
                clearTransientResults();
              }}
            >
              Summary Report
            </button>
            <button
              className={`seg-btn ${reportType === "full" ? "active" : ""}`}
              onClick={() => {
                setReportType("full");
                clearTransientResults();
              }}
            >
              Full Explainable Report
            </button>
          </div>
        }
      >
        {!hasMatchingPrediction ? (
          <EmptyState
            title="Live Prediction Data Required"
            description="No live prediction is available for the currently selected record. Run inference on the ECG Analysis page first; synthetic fallback values are disabled."
            actionLabel="Go to ECG Analysis"
            onAction={() => onNavigate("analysis")}
          />
        ) : reportType === "full" && !hasMatchingExplanation ? (
          <EmptyState
            title="Live Grad-CAM Explanation Required for Full Report"
            description={`Prediction is ready for ${activeRecord.record_id}, but no matching 1,000-point Grad-CAM explanation is loaded. Generate Grad-CAM on the ECG Analysis page, or switch to Summary Report.`}
            actionLabel="Go to ECG Analysis"
            onAction={() => onNavigate("analysis")}
          />
        ) : (
          <>
            <div className="kv-list">
              <div className="kv-row">
                <span className="kv-key">Record Identifier</span>
                <span className="kv-val">{previewPayload.record_id}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Model &amp; Calibration</span>
                <span className="kv-val">
                  {previewPayload.model_metadata.model_name} (T = {previewPayload.model_metadata.temperature})
                </span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Positive Predictions (≥ 0.50)</span>
                <span className="kv-val">
                  {Object.entries(previewPayload.predictions)
                    .filter(([, v]) => v)
                    .map(([k]) => k)
                    .join(", ") || "None"}
                </span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Grad-CAM Explanation</span>
                <span className="kv-val">
                  {previewPayload.explanation
                    ? `${previewPayload.explanation.target_class} · 1,000 samples · Peak ${previewPayload.explanation.peak_activation_time_s}s`
                    : "Excluded (Summary mode)"}
                </span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Authenticated Additional Data (AAD)</span>
                <span className="kv-val">schema_version, report_id, record_id, target_class, timestamp_utc</span>
              </div>
            </div>

            <details className="code-details">
              <summary>Inspect Actual Report JSON Payload (Schema v{previewPayload.schema_version})</summary>
              <pre className="code-pre">
                {reportType === "full"
                  ? JSON.stringify(
                      {
                        ...previewPayload,
                        explanation: {
                          ...previewPayload.explanation,
                          heatmap: `[1,000 live Grad-CAM values: ${previewPayload.explanation.heatmap.slice(0, 5).join(", ")} ...]`,
                        },
                      },
                      null,
                      2
                    )
                  : JSON.stringify(previewPayload, null, 2)}
              </pre>
            </details>

            <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginTop: 16 }}>
              <button
                className="btn btn-teal"
                onClick={handleEncryptedTransmission}
                disabled={isTransmitting || !canTransmit}
              >
                <Lock size={14} />
                {isTransmitting ? "Transmitting..." : "Encrypt & Transmit"}
              </button>
              <button
                className="btn btn-outline"
                onClick={handlePlaintextTransmission}
                disabled={isTransmitting || !canTransmit}
              >
                <Send size={14} />
                Transmit Plaintext Baseline
              </button>
            </div>
          </>
        )}
      </SectionCard>

      {/* Live Results & Adversarial Testing */}
      <div className="two-col-grid">
        <SectionCard
          title="2. Encrypted Envelope &amp; Attack Demonstrations"
          subtitle="Ciphertext, 96-bit nonce, and AAD stay in transit; secret keys remain strictly on the server."
        >
          {encryptedEnvelope ? (
            <>
              <div className="notice-banner success" style={{ marginBottom: 12 }}>
                <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <strong>1. Encryption Confirmed (POST /reports/encrypt):</strong> Fresh 96-bit nonce
                  and AES-256-GCM ciphertext generated on the server.
                </div>
              </div>

              <div className="kv-list">
                <div className="kv-row">
                  <span className="kv-key">Envelope Schema</span>
                  <span className="kv-val">{encryptedEnvelope.schema_version}</span>
                </div>
                <div className="kv-row">
                  <span className="kv-key">96-bit Nonce (Base64)</span>
                  <span className="kv-val" style={{ fontFamily: "var(--mono)", fontSize: 12 }}>
                    {encryptedEnvelope.nonce_b64}
                  </span>
                </div>
              </div>

              <details className="code-details">
                <summary>Inspect Envelope Ciphertext &amp; AAD (Base64)</summary>
                <pre className="code-pre">
                  {JSON.stringify(encryptedEnvelope, null, 2)}
                </pre>
              </details>

              <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginTop: 16 }}>
                <button
                  className="btn btn-danger-outline"
                  onClick={handleTamperAttack}
                  disabled={isTransmitting || !backendOnline}
                >
                  <Flame size={14} />
                  Simulate Ciphertext Bit-Flip
                </button>
                <button
                  className="btn btn-danger-outline"
                  onClick={handleReplayAttack}
                  disabled={isTransmitting || !backendOnline}
                >
                  <RefreshCw size={14} />
                  Simulate Replay Attack
                </button>
                <button
                  className="btn btn-danger-outline"
                  onClick={handleInvalidEnvelopeAttack}
                  disabled={isTransmitting || !backendOnline}
                >
                  <AlertTriangle size={14} />
                  Simulate Invalid Envelope
                </button>
              </div>
            </>
          ) : (
            <EmptyState
              title="No Encrypted Envelope in Transit"
              description="Click 'Encrypt & Transmit' above to inspect the generated envelope and test ciphertext tampering, replay, or invalid envelope rejection."
            />
          )}

          {attackResult && (
            <div className={`notice-banner ${attackResult.blocked ? "danger" : "warning"}`} style={{ marginTop: 14 }}>
              <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>{attackResult.title}</strong>
                <div>{attackResult.detail}</div>
                {attackResult.blocked && (
                  <div style={{ marginTop: 4, fontWeight: 600 }}>
                    Decryption aborted — 0 bytes of plaintext released.
                  </div>
                )}
              </div>
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="3. Receiver Verification, Receipt &amp; Decryption"
          subtitle="Ingestion receipt from POST /reports/ingest and server-side decryption via POST /reports/decrypt."
        >
          {transmissionError && (
            <ErrorState title="Transmission Error" description={transmissionError} />
          )}

          {!transmissionError && !serverReceipt && (
            <EmptyState
              title="Awaiting Receiver Confirmation"
              description="Transmit an encrypted or plaintext report to inspect the receiver's verification receipt and application-body sizes."
            />
          )}

          {liveMetrics && (
            <div className="metrics-grid-3" style={{ gridTemplateColumns: "repeat(2, minmax(0, 1fr))", marginBottom: 14 }}>
              <MetricCard
                label="Plaintext Report Body"
                value={`${liveMetrics.plainBytes.toLocaleString()} B`}
                caption="Serialized JSON body"
              />
              <MetricCard
                label="Sent Application Body"
                value={`${liveMetrics.appBodyBytes.toLocaleString()} B`}
                caption={`+${liveMetrics.overheadPct}% vs plaintext body`}
              />
              <MetricCard
                label="Client Observed Round-Trip"
                value={`${liveMetrics.totalRoundtripMs} ms`}
                caption="Local HTTP loopback (not Internet)"
              />
              <MetricCard
                label="Receiver Processing"
                value={`${liveMetrics.serverProcMs} ms`}
                caption="Server verify, decrypt & validate"
              />
            </div>
          )}

          {serverReceipt && (
            <>
              <div className="notice-banner success" style={{ marginBottom: 10 }}>
                <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <strong>2. Receiver Ingestion Confirmed (HTTP 200):</strong>{" "}
                  Report <code style={{ fontFamily: "var(--mono)" }}>{serverReceipt.report_id}</code> accepted as{" "}
                  <strong>{serverReceipt.payload_type}</strong>.
                </div>
              </div>

              <div className="kv-list" style={{ marginBottom: 10 }}>
                <div className="kv-row">
                  <span className="kv-key">3a. Cryptographic Auth (AEAD Tag)</span>
                  <span className="kv-val">
                    {serverReceipt.verification?.cryptographic_auth ? "Verified (AES-256-GCM)" : "Not Encrypted (Plaintext Baseline)"}
                  </span>
                </div>
                <div className="kv-row">
                  <span className="kv-key">3b. Semantic AAD Consistency</span>
                  <span className="kv-val">
                    {serverReceipt.verification?.semantic_consistency ? "Verified" : "Failed"}
                  </span>
                </div>
                <div className="kv-row">
                  <span className="kv-key">3c. Freshness &amp; Replay Check</span>
                  <span className="kv-val">
                    {serverReceipt.verification?.freshness_verified ? "Verified (In-memory cache)" : "Failed"}
                  </span>
                </div>
              </div>

              <details className="code-details">
                <summary>Actual Receiver Receipt JSON</summary>
                <pre className="code-pre">{JSON.stringify(serverReceipt, null, 2)}</pre>
              </details>

              {encryptedEnvelope && (
                <div style={{ marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--border-light)" }}>
                  <button
                    className="btn btn-blue"
                    onClick={handleDecryptAndInspect}
                    disabled={isDecrypting || !backendOnline}
                  >
                    <Unlock size={14} />
                    {isDecrypting ? "Decrypting on Server..." : "Decrypt & Inspect Verified Report"}
                  </button>
                </div>
              )}
            </>
          )}

          {decryptError && (
            <div style={{ marginTop: 12 }}>
              <ErrorState title="Decryption Failed" description={decryptError} />
            </div>
          )}

          {decryptedReport && (
            <div style={{ marginTop: 14 }}>
              <div className="notice-banner success" style={{ marginBottom: 8 }}>
                <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <strong>4. Decryption Confirmed (POST /reports/decrypt):</strong> Authenticated
                  plaintext recovered on the backend without exposing keys to the browser.
                </div>
              </div>

              <details className="code-details" open>
                <summary>Decrypted Report Returned by Backend</summary>
                <pre className="code-pre">
                  {decryptedReport.explanation?.heatmap
                    ? JSON.stringify(
                        {
                          ...decryptedReport,
                          explanation: {
                            ...decryptedReport.explanation,
                            heatmap: `[1,000 recovered Grad-CAM values: ${decryptedReport.explanation.heatmap.slice(0, 5).join(", ")} ...]`,
                          },
                        },
                        null,
                        2
                      )
                    : JSON.stringify(decryptedReport, null, 2)}
                </pre>
              </details>
            </div>
          )}
        </SectionCard>
      </div>

      {/* Verified Phase 2 Benchmark Reference & Scope Disclosures */}
      <SectionCard
        title="Verified Phase 2 Benchmark Reference (2,000 Transmission Trials + 500 Attack Trials)"
        subtitle="Directly observed measurements from reports/transmission_benchmark_summary.json over local HTTP loopback."
      >
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Configuration (n=500 each)</th>
                <th>App Body Size</th>
                <th>App Body Overhead</th>
                <th>Pure Crypto Mean</th>
                <th>Observed E2E Mean</th>
                <th>E2E Delta vs Plaintext</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Summary Plaintext</td>
                <td>650 B</td>
                <td>0.0%</td>
                <td>—</td>
                <td>3.0511 ms</td>
                <td>—</td>
              </tr>
              <tr>
                <td>Summary Encrypted</td>
                <td>1,218 B</td>
                <td>+87.38%</td>
                <td>0.0618 ms</td>
                <td>3.2779 ms</td>
                <td>+0.2268 ms (+7.43%)</td>
              </tr>
              <tr>
                <td>Full Explainable Plaintext</td>
                <td>5,561 B</td>
                <td>0.0%</td>
                <td>—</td>
                <td>3.9337 ms</td>
                <td>—</td>
              </tr>
              <tr>
                <td>Full Explainable Encrypted</td>
                <td>7,762 B</td>
                <td>+39.58%</td>
                <td>0.0969 ms</td>
                <td>4.2558 ms</td>
                <td>+0.3221 ms (+8.19%)</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div className="notice-banner blue" style={{ marginTop: 14 }}>
          <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Measurement &amp; Security Scope:</strong> Payload sizes measure serialized HTTP
            application bodies only (excluding HTTP, TCP/IP, and link-layer headers). Latency
            measurements reflect local HTTP loopback on Windows 11, not public Internet conditions.
            The 100.0% (500/500) rejection rate applies strictly to the five tested synthetic attack
            classes and does not claim universal security. Replay protection uses a single-process
            in-memory cache.
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
