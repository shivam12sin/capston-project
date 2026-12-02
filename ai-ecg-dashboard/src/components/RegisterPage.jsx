import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Eye, EyeOff, HeartPulse, UserPlus } from "lucide-react";
import { api } from "../services/api";
import { ErrorState } from "./ui/StateFeedback";

export default function RegisterPage({ backendOnline, onAuthSuccess }) {
  const navigate = useNavigate();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [specialty, setSpecialty] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!backendOnline) return;
    setError(null);

    if (fullName.trim().length < 2) {
      setError("Full name must be at least 2 characters.");
      return;
    }
    if (password.length < 8 || !/[a-zA-Z]/.test(password) || !/\d/.test(password)) {
      setError("Password must be at least 8 characters and include a letter and a number.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await api.registerDoctor({
        full_name: fullName.trim(),
        email: email.trim(),
        specialty: specialty.trim(),
        password,
        confirm_password: confirmPassword,
      });
      onAuthSuccess(res.doctor);
      navigate("/", { replace: true });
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
            <p className="auth-subtitle">Register Doctor Account</p>
          </div>
        </div>

        {!backendOnline && (
          <div style={{ marginBottom: 14 }}>
            <ErrorState
              title="Backend Unavailable"
              description="Cannot register while the FastAPI backend is offline."
            />
          </div>
        )}

        {error && (
          <div style={{ marginBottom: 14 }}>
            <ErrorState title="Registration Error" description={error} />
          </div>
        )}

        <form onSubmit={handleSubmit} className="auth-stack">
          <div className="auth-field">
            <label htmlFor="reg-name">Full Name</label>
            <input
              id="reg-name"
              type="text"
              className="select-input"
              placeholder="Dr. A. Sharma"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
            />
          </div>

          <div className="auth-field">
            <label htmlFor="reg-email">Email Address</label>
            <input
              id="reg-email"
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
            <label htmlFor="reg-specialty">Specialty (Optional)</label>
            <input
              id="reg-specialty"
              type="text"
              className="select-input"
              placeholder="Cardiology"
              value={specialty}
              onChange={(e) => setSpecialty(e.target.value)}
            />
          </div>

          <div className="auth-field">
            <label htmlFor="reg-password">Password (min 8 chars, letters + numbers)</label>
            <div className="password-input-wrap">
              <input
                id="reg-password"
                type={showPassword ? "text" : "password"}
                className="select-input"
                placeholder="Create a strong password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="new-password"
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

          <div className="auth-field">
            <label htmlFor="reg-confirm">Confirm Password</label>
            <input
              id="reg-confirm"
              type={showPassword ? "text" : "password"}
              className="select-input"
              placeholder="Re-enter password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              autoComplete="new-password"
              required
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: "100%", justifyContent: "center" }}
            disabled={!backendOnline || submitting}
          >
            <UserPlus size={15} />
            {submitting ? "Creating Account..." : "Create Account"}
          </button>
        </form>

        <p className="auth-footer-link">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      </div>
    </div>
  );
}
