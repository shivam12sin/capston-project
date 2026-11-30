import { RefreshCw } from "lucide-react";

export default function StatusIndicator({ status, device, onRetry }) {
  const isOnline = status === "ok";
  const isChecking = status === "checking" || !status;

  const stateClass = isChecking ? "checking" : isOnline ? "online" : "offline";
  const label = isChecking
    ? "Checking backend..."
    : isOnline
    ? `Backend Connected (${device || "cpu"})`
    : "Backend Unavailable";

  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
      <span className={`status-indicator ${stateClass}`} title={label}>
        <span className="status-dot-sm" />
        <span>{label}</span>
      </span>
      {!isOnline && !isChecking && onRetry && (
        <button className="btn btn-outline btn-sm" onClick={onRetry} title="Retry backend connection">
          <RefreshCw size={12} />
          Retry
        </button>
      )}
    </div>
  );
}
