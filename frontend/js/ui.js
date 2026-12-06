const Ui = {
  escape(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },

  toast(message, kind = "info", timeout = 4000) {
    const container = document.getElementById("toasts");
    const toast = document.createElement("div");
    toast.className = `toast ${kind}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
      toast.classList.add("leaving");
      setTimeout(() => toast.remove(), 220);
    }, timeout);
  },

  timeAgo(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "never";
    const value = Math.max(0, Math.round(seconds));
    if (value < 5) return "just now";
    if (value < 60) return `${value}s ago`;
    if (value < 3600) return `${Math.floor(value / 60)} min ago`;
    if (value < 86400) return `${Math.floor(value / 3600)} h ago`;
    return `${Math.floor(value / 86400)} d ago`;
  },

  clock(value) {
    return new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  },

  dateTime(value) {
    return new Date(value).toLocaleString([], {
      month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
  },

  distance(meters) {
    if (meters === null || meters === undefined) return "unknown";
    return meters < 1000 ? `${Math.round(meters)} m` : `${(meters / 1000).toFixed(2)} km`;
  },

  coordinate(value) {
    return Number(value).toFixed(6);
  },

  initials(name) {
    return String(name || "?")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join("");
  },

  setText(id, text) {
    document.getElementById(id).textContent = text;
  },

  setTone(element, tone) {
    element.classList.remove("tone-ok", "tone-danger", "tone-warning", "tone-info");
    if (tone) element.classList.add(`tone-${tone}`);
  },
};
