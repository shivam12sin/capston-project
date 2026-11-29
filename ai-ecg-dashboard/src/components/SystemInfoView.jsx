export default function SystemInfoView({ backendHealth, backendMetadata }) {
  return (
    <div className="two-col-grid">
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Deep Learning Model &amp; Dataset</h2>
            <p className="card-subtitle">PTB-XL v1.0.3 · 100 Hz · 12-Lead ECG</p>
          </div>
        </div>

        <div className="kv-list">
          <div className="kv-row">
            <span className="kv-key">Architecture</span>
            <span className="kv-val">Baseline 1D CNN (186,693 params)</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Checkpoint</span>
            <span className="kv-val">baseline_1dcnn_best.pt</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Validation Macro-AUC (Fold 9)</span>
            <span className="kv-val">0.8930 (Best: 0.9295 sample)</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Calibration Temperature</span>
            <span className="kv-val">T = {backendMetadata?.temperature || "1.113"}</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Target Classes</span>
            <span className="kv-val">NORM, MI, STTC, CD, HYP</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Compute Device</span>
            <span className="kv-val">{backendHealth?.device || "CPU"}</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Held-Out Test Set (Fold 10)</span>
            <span className="kv-val" style={{ color: "#0284c7" }}>Strictly Protected &amp; Untouched</span>
          </div>
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Cryptographic Security &amp; Scope</h2>
            <p className="card-subtitle">NIST SP 800-38D AES-256-GCM AEAD</p>
          </div>
        </div>

        <div className="kv-list">
          <div className="kv-row">
            <span className="kv-key">Encryption Cipher</span>
            <span className="kv-val">AES-256-GCM (256-bit key)</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Nonce / IV</span>
            <span className="kv-val">Fresh 96-bit random per report</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Authentication Tag</span>
            <span className="kv-val">128-bit AEAD integrity tag</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Replay Protection</span>
            <span className="kv-val">In-memory cache + 300s timestamp window</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Transport Scope</span>
            <span className="kv-val">Local HTTP loopback (production requires TLS 1.3)</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Key Management</span>
            <span className="kv-val">Server env key (production requires PKI / HSM)</span>
          </div>
        </div>
      </section>
    </div>
  );
}

