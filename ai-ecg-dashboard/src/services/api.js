/**
 * API Service for ECG Intelligence Backend.
 * Uses HttpOnly cookie sessions (`credentials: "include"`) and X-CSRF-Token headers.
 * Never stores session tokens in localStorage/sessionStorage or embeds secret keys.
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const STATE_CHANGING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

let cachedCsrfToken = null;

function readCsrfCookie() {
  try {
    const match = document.cookie
      .split("; ")
      .find((row) => row.startsWith("ecg_csrf="));
    return match ? decodeURIComponent(match.split("=")[1]) : null;
  } catch {
    return null;
  }
}

async function ensureCsrfToken() {
  const fromCookie = readCsrfCookie();
  if (fromCookie) {
    cachedCsrfToken = fromCookie;
    return fromCookie;
  }
  if (cachedCsrfToken) {
    return cachedCsrfToken;
  }
  const res = await fetch(`${API_BASE_URL}/auth/csrf`, {
    method: "GET",
    credentials: "include",
  });
  if (res.ok) {
    const data = await res.json();
    cachedCsrfToken = data.csrf_token || null;
  }
  return cachedCsrfToken;
}

export function clearCachedCsrf() {
  cachedCsrfToken = null;
}

async function request(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const method = (options.method || "GET").toUpperCase();

  let csrfHeader = {};
  if (STATE_CHANGING_METHODS.has(method)) {
    const csrfToken = await ensureCsrfToken();
    if (csrfToken) {
      csrfHeader = { "X-CSRF-Token": csrfToken };
    }
  }

  const headers = {
    "Content-Type": "application/json",
    ...csrfHeader,
    ...options.headers,
  };

  try {
    const response = await fetch(url, {
      ...options,
      method,
      headers,
      credentials: "include",
    });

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

  // Authentication & Doctor Profile
  getCsrf: () => request("/auth/csrf"),
  registerDoctor: async (body) => {
    const res = await request("/auth/register", { method: "POST", body: JSON.stringify(body) });
    if (res?.csrf_token) cachedCsrfToken = res.csrf_token;
    return res;
  },
  loginDoctor: async (body) => {
    const res = await request("/auth/login", { method: "POST", body: JSON.stringify(body) });
    if (res?.csrf_token) cachedCsrfToken = res.csrf_token;
    return res;
  },
  logoutDoctor: async () => {
    try {
      return await request("/auth/logout", { method: "POST" });
    } finally {
      clearCachedCsrf();
    }
  },
  getMe: () => request("/auth/me"),
  updateProfile: (body) => request("/auth/me", { method: "PATCH", body: JSON.stringify(body) }),

  // Multi-Doctor Sharing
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
