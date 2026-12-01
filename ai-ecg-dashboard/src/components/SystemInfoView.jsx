import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";

export default function SystemInfoView({ backendHealth, backendMetadata }) {
  const isOnline = backendHealth?.status === "ok";

  return (
    <div>
      <PageHeader
        eyebrow="Academic Capstone Reference"
        title="An Explainable Deep Learning Framework for ECG-Based Cardiovascular Disease Detection with Secure Encrypted Medical Data Transmission"
        description="Verified experimental parameters, validation metrics, and architectural limitations from docs/data_card.md, reports/model_comparison.json, reports/transmission_benchmark_summary.json, and backend/config.py."
      />

      <div className="two-col-grid">
        <SectionCard title="1. Dataset (PTB-XL v1.0.3)" subtitle="PhysioNet 12-lead clinical ECG database">
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Total Records &amp; Patients</span>
              <span className="kv-val">21,799 records · 18,869 unique patients</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Signal Format</span>
              <span className="kv-val">12 leads (I–V6) · 100 Hz · 1,000 samples (10.0s)</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Target Superclasses (Fixed Order)</span>
              <span className="kv-val">NORM, MI, STTC, CD, HYP</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Patient-Aware Split</span>
              <span className="kv-val">Folds 1–8 Train (17,418) · Fold 9 Val (2,183)</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Held-Out Test Set (Fold 10)</span>
              <span className="kv-val" style={{ color: "var(--teal-hover)" }}>2,198 records — Frozen &amp; untouched</span>
            </div>
          </div>
        </SectionCard>

        <SectionCard title="2. Signal Preprocessing" subtitle="Strict training/inference parity">
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Tensor Shape</span>
              <span className="kv-val">(1, 12, 1000) float32</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Normalization</span>
              <span className="kv-val">Channel-wise z-score via norm_stats.json</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Statistics Scope</span>
              <span className="kv-val">Fitted strictly on Training Folds 1–8</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Numerical Guard</span>
              <span className="kv-val">Rejects NaN / Inf inputs (HTTP 400)</span>
            </div>
          </div>
        </SectionCard>

        <SectionCard title="3. Model Architecture" subtitle="Compared 1D deep learning architectures">
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Active Inference Model</span>
              <span className="kv-val">
                {isOnline ? `${backendHealth.model_name} (${backendHealth.checkpoint_path})` : "Baseline 1D CNN (baseline_1dcnn_best.pt)"}
              </span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Baseline 1D CNN Parameters</span>
              <span className="kv-val">186,693 trainable parameters</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">ResNet-1D Parameters</span>
              <span className="kv-val">413,093 trainable parameters</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Attention-1DCNN Parameters</span>
              <span className="kv-val">121,413 trainable parameters</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Training Loss &amp; Threshold</span>
              <span className="kv-val">BCEWithLogitsLoss · Binary threshold {backendMetadata?.decision_threshold ?? "0.5"}</span>
            </div>
          </div>
        </SectionCard>

        <SectionCard title="4. Validation Results (Fold 9)" subtitle="Verified from reports/model_comparison.json">
          <table className="data-table">
            <thead>
              <tr>
                <th>Model</th>
                <th>Params</th>
                <th>Macro-AUC</th>
                <th>Macro-F1</th>
                <th>Micro-F1</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>Baseline 1D CNN</strong></td>
                <td>186,693</td>
                <td><strong>0.9295</strong></td>
                <td>0.7244</td>
                <td>0.7746</td>
              </tr>
              <tr>
                <td>Attention-1DCNN</td>
                <td>121,413</td>
                <td>0.9219</td>
                <td>0.7252</td>
                <td>0.7612</td>
              </tr>
              <tr>
                <td>ResNet-1D</td>
                <td>413,093</td>
                <td>0.9140</td>
                <td>0.7012</td>
                <td>0.7541</td>
              </tr>
            </tbody>
          </table>
        </SectionCard>

        <SectionCard title="5. Probability Calibration" subtitle="Post-hoc temperature scaling on Fold 9">
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Baseline 1D CNN Temperature</span>
              <span className="kv-val">T = 1.1126 (configured: {backendMetadata?.temperature ?? "1.113"})</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Baseline ECE (Uncalibrated → Calibrated)</span>
              <span className="kv-val">0.0240 → 0.0207</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Attention-1DCNN (T = 1.2150)</span>
              <span className="kv-val">ECE 0.0287 → 0.0188</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">ResNet-1D (T = 1.6563)</span>
              <span className="kv-val">ECE 0.0570 → 0.0361</span>
            </div>
          </div>
        </SectionCard>

        <SectionCard title="6. Temporal Explainability" subtitle="Class-specific 1D Grad-CAM">
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Target Layer</span>
              <span className="kv-val">Final convolutional block (Conv4)</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Output Attribution</span>
              <span className="kv-val">1,000-sample heatmap normalized to [0.0, 1.0]</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Lead Ranking</span>
              <span className="kv-val">Normalized lead energy in ±0.5s window around peak</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Epistemic Scope</span>
              <span className="kv-val">Reflects model feature sensitivity, not causality</span>
            </div>
          </div>
        </SectionCard>

        <SectionCard title="7. Cryptographic Protocol" subtitle="NIST SP 800-38D AES-256-GCM AEAD">
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Cipher &amp; Key Size</span>
              <span className="kv-val">AES-256-GCM (256-bit key)</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Nonce &amp; Auth Tag</span>
              <span className="kv-val">Fresh 96-bit CSPRNG nonce · 128-bit AEAD tag</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Authenticated Metadata (AAD)</span>
              <span className="kv-val">schema_version, report_id, record_id, target_class, timestamp_utc</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Key Isolation</span>
              <span className="kv-val">Loaded server-side via env; never sent to browser</span>
            </div>
          </div>
        </SectionCard>

        <SectionCard title="8. Replay &amp; Freshness Protection" subtitle="Receiver-side validation before acceptance">
          <div className="kv-list">
            <div className="kv-row">
              <span className="kv-key">Replay Store</span>
              <span className="kv-val">In-memory sliding cache (global_replay_cache)</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Freshness Window</span>
              <span className="kv-val">300 seconds timestamp skew validation</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Semantic Cross-Check</span>
              <span className="kv-val">Verifies AAD fields match decrypted report payload</span>
            </div>
            <div className="kv-row">
              <span className="kv-key">Schema Enforcement</span>
              <span className="kv-val">Pydantic ExplainableECGReport v2.0.0</span>
            </div>
          </div>
        </SectionCard>
      </div>

      <SectionCard
        title="9. Benchmark Methodology &amp; 10. System Limitations"
        subtitle="Experimental boundaries and production constraints"
      >
        <div className="two-col-grid">
          <div>
            <h3 style={{ margin: "0 0 8px", fontSize: 13.5, color: "var(--navy-primary)" }}>
              Benchmark Methodology (Phase 2)
            </h3>
            <p style={{ margin: 0, fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.6 }}>
              Evaluated across 2,000 transmission trials (500 per configuration after 50 warm-up runs)
              and 500 synthetic adversarial trials (100 per attack class) against FastAPI on local
              loopback HTTP (Windows 11, Python 3.12.0). Report serialization occurs once and is
              reused by AES-GCM encryption to avoid overlapping timings. Full explainable encrypted
              payloads increase serialized HTTP application body size by +39.58% (5,561 B to 7,762 B)
              and observed E2E latency by +0.3221 ms (+8.19%).
            </p>
          </div>

          <div>
            <h3 style={{ margin: "0 0 8px", fontSize: 13.5, color: "var(--navy-primary)" }}>
              Documented Limitations
            </h3>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.65 }}>
              <li>Local HTTP loopback benchmarks do not represent public Internet latency or packet loss.</li>
              <li>AES-GCM payload encryption does not replace transport-layer TLS 1.3 security.</li>
              <li>Pre-shared symmetric key distribution is a prototype limitation (production requires PKI/HSM).</li>
              <li>In-memory replay protection operates per process and does not sync across multiple backend workers.</li>
              <li>This application is a research prototype, not a clinically validated medical device.</li>
            </ul>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
