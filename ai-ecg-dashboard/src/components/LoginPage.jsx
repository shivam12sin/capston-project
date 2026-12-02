import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Eye, EyeOff, HeartPulse, LogIn, ShieldCheck } from "lucide-react";
import { api } from "../services/api";
import { ErrorState } from "./ui/StateFeedback";

export default function LoginPage({ backendOnline, onAuthSuccess }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const destination = location.state?.from?.pathname || "/";

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!backendOnline) return;
    setSubmitting(true);
    setError(null);

    try {
      const res = await api.loginDoctor({ email, password });
      onAuthSuccess(res.doctor);
      navigate(destination, { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="auth-brand">
          <div className="brand-mark">
            <HeartPulse size={20} />
          </div>
          <div>
            <h1 className="auth-title">ECG Intelligence</h1>
            <p className="auth-subtitle">Doctor Sign In</p>
          </div>
        </div>

        {!backendOnline && (
          <div style={{ marginBottom: 14 }}>
            <ErrorState
              title="Backend Unavailable"
              description="Cannot sign in while the FastAPI backend is offline."
            />
          </div>
        )}

        {error && (
          <div style={{ marginBottom: 14 }}>
            <ErrorState title="Sign In Failed" description={error} />
          </div>
        )}

        <form onSubmit={handleSubmit} className="auth-stack">
          <div className="auth-field">
            <label htmlFor="login-email">Email Address</label>
            <input
              id="login-email"
              type="email"
              className="select-input"
              placeholder="doctor@clinic.example"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              required
            />
          </div>

          <div className="auth-field">
            <label htmlFor="login-password">Password</label>
            <div className="password-input-wrap">
              <input
                id="login-password"
                type={showPassword ? "text" : "password"}
                className="select-input"
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="password-toggle-btn"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: "100%", justifyContent: "center" }}
            disabled={!backendOnline || submitting}
          >
            <LogIn size={15} />
            {submitting ? "Signing In..." : "Sign In"}
          </button>
        </form>

        <p className="auth-footer-link">
          New to ECG Intelligence? <Link to="/register">Create a doctor account</Link>
        </p>

        <div className="disclaimer-banner" style={{ marginTop: 14 }}>
          <ShieldCheck size={15} color="var(--teal-primary)" style={{ flexShrink: 0, marginTop: 2 }} />
          <span>
            Authenticated with HttpOnly session cookies and CSRF protection. Academic research
            prototype only.
          </span>
        </div>
      </div>
    </div>
  );
}
