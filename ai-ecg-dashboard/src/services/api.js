/**
 * API Service for ECG Capstone Backend.
 * Communicates with FastAPI server at VITE_API_URL or http://127.0.0.1:8000.
 * Never embeds secrets or encryption keys in browser code.
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";
const TOKEN_STORAGE_KEY = "ecg_intelligence_session_token";

export function getAuthToken() {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token) {
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    }
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

export function clearAuthToken() {
  try {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
}

async function request(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const token = getAuthToken();
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  try {
    const response = await fetch(url, { ...options, headers });
    if (!response.ok) {
      let errorDetail = `HTTP ${response.status}: ${response.statusText}`;
      try {
        const errorJson = await response.json();
        if (errorJson.detail) {
          errorDetail =
            typeof errorJson.detail === "string"
              ? errorJson.detail
              : JSON.stringify(errorJson.detail);
        }
      } catch {
        // Response was not JSON
      }
      throw new Error(errorDetail);
    }
    return await response.json();
  } catch (err) {
    if (err.name === "TypeError" && err.message.includes("fetch")) {
      throw new Error(
        `Cannot connect to backend at ${API_BASE_URL}. Ensure the FastAPI server is running.`,
        { cause: err }
      );
    }
    throw err;
  }
}

export const api = {
  getHealth: () => request("/health"),
  getMetadata: () => request("/metadata"),
  getDemoRecords: () => request("/records/demo"),
  predict: (body) => request("/predict", { method: "POST", body: JSON.stringify(body) }),
  explain: (body) => request("/explain", { method: "POST", body: JSON.stringify(body) }),
  encryptReport: (body) => request("/reports/encrypt", { method: "POST", body: JSON.stringify(body) }),
  decryptReport: (body) => request("/reports/decrypt", { method: "POST", body: JSON.stringify(body) }),
  ingestReport: (body) => request("/reports/ingest", { method: "POST", body: JSON.stringify(body) }),
  ingestPlaintextReport: (body) =>
    request("/reports/ingest-plaintext", { method: "POST", body: JSON.stringify(body) }),

  // Multi-doctor auth & sharing
  registerDoctor: (body) => request("/auth/register", { method: "POST", body: JSON.stringify(body) }),
  loginDoctor: (body) => request("/auth/login", { method: "POST", body: JSON.stringify(body) }),
  logoutDoctor: () => request("/auth/logout", { method: "POST" }),
  getMe: () => request("/auth/me"),
  getDoctors: () => request("/doctors"),
  sendSharedReport: (body) => request("/sharing/send", { method: "POST", body: JSON.stringify(body) }),
  getInbox: () => request("/sharing/inbox"),
  getSentReports: () => request("/sharing/sent"),
  decryptSharedReport: (reportId) =>
    request(`/sharing/${encodeURIComponent(reportId)}/decrypt`, { method: "POST" }),
  acknowledgeSharedReport: (reportId) =>
    request(`/sharing/${encodeURIComponent(reportId)}/acknowledge`, { method: "POST" }),
  getAuditEvents: () => request("/sharing/audit"),
};
