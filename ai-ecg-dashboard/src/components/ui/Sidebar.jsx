import { HeartPulse, X } from "lucide-react";
import StatusIndicator from "./StatusIndicator";
import { NAV_ITEMS, SECONDARY_NAV_ITEMS } from "../../constants/navigation";

export default function Sidebar({
  activePage,
  onSelectPage,
  backendHealth,
  onRetryHealth,
  mobileOpen,
  onCloseMobile,
}) {
  const renderNavButton = ({ id, label, icon: Icon }) => (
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
  );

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
              <HeartPulse size={19} />
            </div>
            <div>
              <h2 className="brand-title">ECG Intelligence</h2>
              <p className="brand-subtitle">AI Analysis &amp; Sharing</p>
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

        <p className="nav-section-label">Workspace</p>

        <nav className="sidebar-nav">
          {NAV_ITEMS.map(renderNavButton)}
        </nav>

        <div className="sidebar-footer">
          <nav className="sidebar-nav" aria-label="Secondary Navigation">
            {SECONDARY_NAV_ITEMS.map(renderNavButton)}
          </nav>

          <StatusIndicator
            status={backendHealth?.status}
            device={backendHealth?.device}
            onRetry={onRetryHealth}
          />
        </div>
      </aside>
    </>
  );
}
