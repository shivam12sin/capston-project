export default function MetricCard({ label, value, caption, icon: Icon }) {
  return (
    <div className="metric-card">
      <div className="metric-card-top">
        <span className="metric-label">{label}</span>
        {Icon && <Icon size={16} className="metric-icon" />}
      </div>
      <p className="metric-value">{value}</p>
      {caption && <p className="metric-caption">{caption}</p>}
    </div>
  );
}
