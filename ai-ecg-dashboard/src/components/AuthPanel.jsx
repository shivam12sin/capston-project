import { useState } from "react";
import { UserCheck, UserPlus, LogIn, ShieldCheck } from "lucide-react";
import { api, setAuthToken } from "../services/api";
import SectionCard from "./ui/SectionCard";
import { ErrorState } from "./ui/StateFeedback";

export default function AuthPanel({ backendOnline, onAuthSuccess }) {
  const [mode, setMode] = useState("login"); // "login" | "register"
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [specialty, setSpecialty] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!backendOnline) return;
    setSubmitting(true);
    setError(null);

    try {
      const res =
        mode === "register"
          ? await api.registerDoctor({ email, full_name: fullName, specialty, password })
          : await api.loginDoctor({ email, password });

      setAuthToken(res.token);
      onAuthSuccess(res.doctor);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <SectionCard
      title={mode === "login" ? "Doctor Sign In" : "Register Doctor Account"}
      subtitle="Authenticate to send encrypted ECG reports, inspect your recipient inbox, and acknowledge deliveries"
      action={
        <div className="seg-toggle">
          <button
            type="button"
            className={mode === "login" ? "active" : ""}
            onClick={() => {
              setMode("login");
              setError(null);
            }}
          >
            Sign In
          </button>
          <button
            type="button"
            className={mode === "register" ? "active" : ""}
            onClick={() => {
              setMode("register");
              setError(null);
            }}
          >
            Register
          </button>
        </div>
      }
    >
      {error && (
        <div style={{ marginBottom: 14 }}>
          <ErrorState title="Authentication Error" message={error} />
        </div>
      )}

      <form onSubmit={handleSubmit} className="auth-form-grid">
        {mode === "register" && (
          <>
            <div className="auth-field">
              <label htmlFor="auth-full-name">Full Name</label>
              <input
                id="auth-full-name"
                type="text"
                className="select-input"
                placeholder="Dr. A. Sharma"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
              />
            </div>

            <div className="auth-field">
              <label htmlFor="auth-specialty">Specialty (Optional)</label>
              <input
                id="auth-specialty"
                type="text"
                className="select-input"
                placeholder="Cardiology"
                value={specialty}
                onChange={(e) => setSpecialty(e.target.value)}
              />
            </div>
          </>
        )}

        <div className="auth-field">
          <label htmlFor="auth-email">Email Address</label>
          <input
            id="auth-email"
            type="email"
            className="select-input"
            placeholder="doctor@hospital.example"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </div>

        <div className="auth-field">
          <label htmlFor="auth-password">
            Password {mode === "register" ? "(min 8 characters)" : ""}
          </label>
          <input
            id="auth-password"
            type="password"
            className="select-input"
            placeholder="••••••••"
            minLength={mode === "register" ? 8 : 1}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>

        <div style={{ gridColumn: "1 / -1", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap", marginTop: 4 }}>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={!backendOnline || submitting}
          >
            {mode === "register" ? <UserPlus size={15} /> : <LogIn size={15} />}
            {submitting
              ? "Authenticating..."
              : mode === "register"
              ? "Create Account & Sign In"
              : "Sign In"}
          </button>

          <span style={{ fontSize: 12, color: "var(--text-muted)", display: "inline-flex", alignItems: "center", gap: 6 }}>
            <UserCheck size={14} color="var(--teal-primary)" />
            Sessions are stored per-tab in <code>sessionStorage</code> for two-browser demonstrations.
          </span>
        </div>
      </form>

      <div className="disclaimer-banner" style={{ marginTop: 14 }}>
        <ShieldCheck size={16} color="var(--teal-primary)" style={{ flexShrink: 0, marginTop: 2 }} />
        <div>
          <strong>Academic Prototype Security Note:</strong> Server-mediated AES-256-GCM encryption
          protects stored envelopes and binds sender/recipient IDs in AAD, while access control relies
          on backend session authorization. Bearer tokens in <code>sessionStorage</code> are accessible
          to page JavaScript and are used for local multi-session demonstration only.
        </div>
      </div>
    </SectionCard>
  );
}
