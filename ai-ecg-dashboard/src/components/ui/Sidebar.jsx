import { HeartPulse, X } from "lucide-react";
import StatusIndicator from "./StatusIndicator";
import { NAV_ITEMS } from "../../constants/navigation";

export default function Sidebar({
  activePage,
  onSelectPage,
  backendHealth,
  onRetryHealth,
  mobileOpen,
  onCloseMobile,
}) {
  return (
    <>
      <div
        className={`mobile-backdrop ${mobileOpen ? "open" : ""}`}
        onClick={onCloseMobile}
      />

      <aside className={`sidebar ${mobileOpen ? "open" : ""}`} aria-label="Primary Navigation">
        <div className="sidebar-brand" style={{ justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
            <div className="brand-mark">
              <HeartPulse size={20} />
            </div>
            <div>
              <h2 className="brand-title">AI-ECG</h2>
              <p className="brand-subtitle">Capstone Prototype</p>
            </div>
          </div>

          {mobileOpen && (
            <button
              className="mobile-menu-btn"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
            >
              <X size={16} />
            </button>
          )}
        </div>

        <p className="nav-section-label">Workflow</p>

        <nav className="sidebar-nav">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={`nav-link ${activePage === id ? "active" : ""}`}
              onClick={() => {
                onSelectPage(id);
                onCloseMobile();
              }}
            >
              <Icon size={17} />
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <StatusIndicator
            status={backendHealth?.status}
            device={backendHealth?.device}
            onRetry={onRetryHealth}
          />
          <div className="research-badge">
            <strong>Research Prototype</strong>
            PTB-XL v1.0.3 (100 Hz) · Fold 9 validation only. Not for clinical diagnosis.
          </div>
        </div>
      </aside>
    </>
  );
}
