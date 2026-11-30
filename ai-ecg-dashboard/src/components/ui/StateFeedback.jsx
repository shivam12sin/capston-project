import { AlertCircle, Inbox, RefreshCw } from "lucide-react";

export function EmptyState({ title, description, actionLabel, onAction }) {
  return (
    <div className="state-box empty">
      <Inbox size={22} />
      <h4>{title}</h4>
      {description && <p>{description}</p>}
      {actionLabel && onAction && (
        <button className="btn btn-teal btn-sm" onClick={onAction} style={{ marginTop: 6 }}>
          {actionLabel}
        </button>
      )}
    </div>
  );
}

export function LoadingState({ title = "Loading...", description }) {
  return (
    <div className="state-box loading">
      <RefreshCw size={20} className="spin" />
      <h4>{title}</h4>
      {description && <p>{description}</p>}
    </div>
  );
}

export function ErrorState({ title = "Request Failed", description, onRetry }) {
  return (
    <div className="state-box error" role="alert">
      <AlertCircle size={22} />
      <h4>{title}</h4>
      {description && <p>{description}</p>}
      {onRetry && (
        <button className="btn btn-danger-outline btn-sm" onClick={onRetry} style={{ marginTop: 6 }}>
          <RefreshCw size={12} />
          Retry
        </button>
      )}
    </div>
  );
}
