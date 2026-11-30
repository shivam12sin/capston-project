import { useState, useMemo } from "react";
import { Activity, Eye, Zap } from "lucide-react";

const LEAD_NAMES = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"];

export default function RealECGChart({
  waveform,
  heatmap = null,
  targetClass = null,
  peakTime = null,
  recordId = "ECG",
}) {
  const [viewMode, setViewMode] = useState("limb"); // "limb" | "precordial" | "all" | single lead index
  const [selectedLeadIdx, setSelectedLeadIdx] = useState(1); // Lead II by default

  const leadsToShow = useMemo(() => {
    if (!waveform || waveform.length < 12) return [];
    if (viewMode === "limb") return [0, 1, 2, 3, 4, 5];
    if (viewMode === "precordial") return [6, 7, 8, 9, 10, 11];
    if (viewMode === "all") return [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
    return [selectedLeadIdx];
  }, [viewMode, selectedLeadIdx, waveform]);

  // Convert raw float array of 1,000 samples into SVG path string
  const renderPath = (samples, height = 100) => {
    if (!samples || samples.length === 0) return "";
    const len = samples.length;
    const midY = height / 2;
    // Auto-scale to fit within height bounds
    const maxVal = Math.max(1.0, ...samples.map((v) => Math.abs(v)));
    const scaleY = (height * 0.4) / maxVal;

    return samples
      .map((val, idx) => {
        const x = (idx / (len - 1)) * 1000;
        const y = midY - val * scaleY;
        return `${idx === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(" ");
  };

  // Convert Grad-CAM heatmap array into SVG attention bar
  const renderHeatmapStrip = (cam, height = 100) => {
    if (!cam || cam.length === 0) return null;
    const len = cam.length;
    // Sample into 50 segments for crisp gradient blocks
    const segments = 50;
    const chunkSize = Math.floor(len / segments);
    const rects = [];

    for (let i = 0; i < segments; i++) {
      const slice = cam.slice(i * chunkSize, (i + 1) * chunkSize);
      const avg = slice.reduce((a, b) => a + b, 0) / (slice.length || 1);
      const x = (i / segments) * 1000;
      const width = 1000 / segments;

      // Color maps from transparent to bright red based on activation
      if (avg > 0.15) {
        rects.push(
          <rect
            key={i}
            x={x}
            y={0}
            width={width + 0.5}
            height={height}
            fill="#ef4444"
            opacity={Math.min(0.45, avg * 0.55)}
          />
        );
      }
    }
    return rects;
  };

  if (!waveform || waveform.length === 0) {
    return (
      <div className="ecg-chart empty-chart">
        <Activity size={32} className="muted" />
        <p className="muted">No ECG signal loaded. Select a record to inspect waveforms.</p>
      </div>
    );
  }

  return (
    <div className="real-ecg-container">
      {/* Controls Bar */}
      <div className="chart-toolbar">
        <div className="chart-pills">
          <button
            className={`pill-btn ${viewMode === "limb" ? "active" : ""}`}
            onClick={() => setViewMode("limb")}
          >
            Limb Leads (I–aVF)
          </button>
          <button
            className={`pill-btn ${viewMode === "precordial" ? "active" : ""}`}
            onClick={() => setViewMode("precordial")}
          >
            Precordial Leads (V1–V6)
          </button>
          <button
            className={`pill-btn ${viewMode === "all" ? "active" : ""}`}
            onClick={() => setViewMode("all")}
          >
            All 12 Leads
          </button>
          <button
            className={`pill-btn ${viewMode === "single" ? "active" : ""}`}
            onClick={() => setViewMode("single")}
          >
            Single Lead Focus
          </button>
        </div>

        {viewMode === "single" && (
          <select
            className="lead-select"
            value={selectedLeadIdx}
            onChange={(e) => setSelectedLeadIdx(Number(e.target.value))}
          >
            {LEAD_NAMES.map((name, idx) => (
              <option key={name} value={idx}>
                Lead {name}
              </option>
            ))}
          </select>
        )}

        {heatmap && (
          <div className="gradcam-active-badge">
            <Zap size={13} />
            <span>Grad-CAM Overlay ({targetClass || "Active"})</span>
            {peakTime !== null && <strong>Peak: {peakTime}s</strong>}
          </div>
        )}
      </div>

      <div className="chart-disclaimer live-data">
        <span>PTB-XL 100 Hz Validation Waveform (Not a live patient monitor)</span>
        <span>Record: {recordId} · 10.0s · 1,000 samples/lead</span>
      </div>

      {/* Grid of Leads */}
      <div className={`real-lead-grid ${viewMode === "all" ? "all-grid" : ""}`}>
        {leadsToShow.map((leadIdx) => {
          const leadName = LEAD_NAMES[leadIdx];
          const samples = waveform[leadIdx] || [];
          const height = viewMode === "single" ? 180 : 90;

          return (
            <div className="real-lead-card" key={leadName}>
              <div className="lead-header">
                <span className="lead-tag">Lead {leadName}</span>
                <span className="lead-stats">
                  min: {Math.min(...samples).toFixed(2)} | max: {Math.max(...samples).toFixed(2)}
                </span>
              </div>

              <div className="svg-wrapper">
                <svg
                  viewBox={`0 0 1000 ${height}`}
                  preserveAspectRatio="none"
                  className="ecg-svg"
                >
                  {/* Grid Lines */}
                  <line
                    x1="0"
                    y1={height / 2}
                    x2="1000"
                    y2={height / 2}
                    stroke="#cbd5e1"
                    strokeWidth="1"
                    strokeDasharray="4 4"
                  />

                  {/* Grad-CAM Heatmap overlay */}
                  {heatmap && renderHeatmapStrip(heatmap, height)}

                  {/* ECG Signal Trace */}
                  <path
                    d={renderPath(samples, height)}
                    fill="none"
                    stroke="#0f172a"
                    strokeWidth="1.6"
                    vectorEffect="non-scaling-stroke"
                  />
                </svg>
              </div>
            </div>
          );
        })}
      </div>

      {/* Time Axis Legend */}
      <div className="time-axis">
        <span>0.0s</span>
        <span>2.5s</span>
        <span>5.0s</span>
        <span>7.5s</span>
        <span>10.0s (1,000 samples @ 100 Hz)</span>
      </div>
    </div>
  );
}
