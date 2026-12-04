const TOKEN_KEY = "clms_token";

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
  async request(path, { method = "GET", body, headers = {} } = {}) {
    const token = this.getToken();
    const requestHeaders = { ...headers };
    if (body !== undefined) requestHeaders["Content-Type"] = "application/json";
    if (token) requestHeaders["Authorization"] = `Bearer ${token}`;

    const response = await fetch(path, {
      method,
      headers: requestHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

    if (response.status === 401 || response.status === 403) {
      if (path !== "/api/v1/auth/login") {
        this.clearToken();
        window.location.href = "index.html";
        throw new Error("Not authorized.");
      }
    }

    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.detail || `Request failed (${response.status}).`);
    }

    if (response.status === 204) return null;
    return response.json();
  },
};
