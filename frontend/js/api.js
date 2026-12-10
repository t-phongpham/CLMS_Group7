const TOKEN_KEY = "clms_token";
const LOGIN_PATH = "/api/v1/auth/login";

class ApiError extends Error {
  constructor(message, status, body) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

const Api = {
  getToken() {
    return localStorage.getItem(TOKEN_KEY);
  },

  setToken(token) {
    localStorage.setItem(TOKEN_KEY, token);
  },

  clearToken() {
    localStorage.removeItem(TOKEN_KEY);
  },

  describe(body, status) {
    if (status === 429) return "Too many failed attempts. Please wait a few minutes and try again.";
    const detail = body && body.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      return detail.map((issue) => issue.msg || String(issue)).join(" ");
    }
    if (body && body.rejection_reason) return body.rejection_reason;
    return `Request failed (${status}).`;
  },

  async request(path, { method = "GET", body } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const token = this.getToken();
    if (token) headers.Authorization = `Bearer ${token}`;

    let response;
    try {
      response = await fetch(path, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        cache: "no-store",
      });
    } catch (error) {
      throw new ApiError("Cannot reach the CLMS server.", 0, null);
    }

    if (response.status === 401 && path !== LOGIN_PATH) {
      this.clearToken();
      window.location.replace("index.html?expired=1");
      throw new ApiError("Your session has expired. Please sign in again.", 401, null);
    }

    if (response.status === 204) return null;
    const data = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(this.describe(data, response.status), response.status, data);
    return data;
  },
};
