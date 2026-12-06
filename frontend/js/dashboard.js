const POLL_INTERVAL_MS = 5000;
const SEEN_ALERTS_KEY = "clms_seen_alerts";

let deviceId = null;
let popupQueue = [];
let popupShowing = false;

function getSeenAlerts() {
  return new Set(JSON.parse(sessionStorage.getItem(SEEN_ALERTS_KEY) || "[]"));
}

function markAlertSeen(eventId) {
  const seen = getSeenAlerts();
  seen.add(eventId);
  sessionStorage.setItem(SEEN_ALERTS_KEY, JSON.stringify([...seen]));
}

function renderDeviceStatus(status) {
  const box = document.getElementById("device-status");
  const zoneLines = status.zones
    .map((zone) => `<div>Zone <strong>${zone.zone_id.slice(0, 8)}</strong>: ` +
      `<span class="state-${zone.confirmed_state}">${zone.confirmed_state}</span>` +
      (zone.evaluation ? ` (${zone.evaluation.distance_m.toFixed(0)} m from center)` : "") + `</div>`)
    .join("");
  box.innerHTML = `
    <div><strong>${status.device.name}</strong> (${status.device.device_type}) — ${status.device.is_active ? "active" : "inactive"}</div>
    ${zoneLines || "<div>No active Safe Zones.</div>"}
  `;
}

function renderSafeZones(zones) {
  const list = document.getElementById("safe-zone-list");
  list.innerHTML = zones
    .map((zone) => `
      <li class="zone-row">
        <span>${zone.name} — ${zone.radius_m} m @ (${zone.center_latitude.toFixed(4)}, ${zone.center_longitude.toFixed(4)})</span>
        <button class="remove-button" data-zone-id="${zone.id}">Remove</button>
      </li>
    `)
    .join("");
  list.querySelectorAll(".remove-button").forEach((button) => {
    button.addEventListener("click", async () => {
      await Api.request(`/api/v1/devices/${deviceId}/safe-zones/${button.dataset.zoneId}`, { method: "DELETE" });
      await refreshSafeZones();
    });
  });
}

async function acknowledgeAlert(eventId) {
  await Api.request(`/api/v1/devices/${deviceId}/alerts/${eventId}/acknowledgment`, { method: "POST" });
}

function showNextPopup() {
  if (popupShowing || popupQueue.length === 0) return;
  popupShowing = true;
  const alert = popupQueue.shift();
  const popup = document.getElementById("alert-popup");
  const ackButton = document.getElementById("popup-ack-button");
  const errorBox = document.getElementById("popup-error");
  document.getElementById("popup-title").textContent = alert.event_type;
  document.getElementById("popup-message").textContent = alert.message;
  errorBox.hidden = true;
  ackButton.disabled = false;
  ackButton.textContent = "Acknowledge";
  popup.hidden = false;
  ackButton.onclick = async () => {
    ackButton.disabled = true;
    ackButton.textContent = "Acknowledging…";
    try {
      await acknowledgeAlert(alert.event_id);
      popup.hidden = true;
      popupShowing = false;
      showNextPopup();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      ackButton.disabled = false;
      ackButton.textContent = "Retry";
    }
  };
}

function renderAlerts(alerts) {
  const list = document.getElementById("alert-list");
  list.innerHTML = alerts
    .slice()
    .reverse()
    .map((alert) => `
      <li class="alert-row">
        <span class="severity-${alert.severity}">[${alert.severity}] ${alert.message}</span>
        <span class="ack-badge">${new Date(alert.timestamp).toLocaleTimeString()}</span>
        <button class="ack-button" data-event-id="${alert.event_id}">Acknowledge</button>
      </li>
    `)
    .join("") || "<li>No alerts yet.</li>";

  list.querySelectorAll(".ack-button").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await acknowledgeAlert(button.dataset.eventId);
        button.textContent = "Acknowledged";
      } catch (error) {
        button.disabled = false;
        button.textContent = "Retry";
        alert(error.message);
      }
    });
  });

  const seen = getSeenAlerts();
  for (const alert of alerts) {
    if (!seen.has(alert.event_id)) {
      markAlertSeen(alert.event_id);
      popupQueue.push(alert);
    }
  }
  showNextPopup();
}

async function refreshStatus() {
  const status = await Api.request(`/api/v1/devices/${deviceId}/status`);
  renderDeviceStatus(status);
}

async function refreshSafeZones() {
  const zones = await Api.request(`/api/v1/devices/${deviceId}/safe-zones`);
  renderSafeZones(zones);
}

async function refreshAlerts() {
  const alerts = await Api.request(`/api/v1/devices/${deviceId}/alerts`);
  renderAlerts(alerts);
}

document.getElementById("safe-zone-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  await Api.request(`/api/v1/devices/${deviceId}/safe-zones`, {
    method: "POST",
    body: {
      device_id: deviceId,
      name: document.getElementById("zone-name").value,
      center_latitude: Number(document.getElementById("zone-lat").value),
      center_longitude: Number(document.getElementById("zone-lon").value),
      radius_m: Number(document.getElementById("zone-radius").value),
    },
  });
  event.target.reset();
  await refreshSafeZones();
});

document.getElementById("logout-button").addEventListener("click", () => {
  Api.clearToken();
  window.location.href = "index.html";
});

async function init() {
  if (!Api.getToken()) {
    window.location.href = "index.html";
    return;
  }
  const devices = await Api.request("/api/v1/me/devices");
  if (devices.length === 0) {
    document.getElementById("device-status").textContent = "No devices linked to this guardian.";
    return;
  }
  deviceId = devices[0].id;
  await Promise.all([refreshStatus(), refreshSafeZones(), refreshAlerts()]);
  setInterval(refreshStatus, POLL_INTERVAL_MS);
  setInterval(refreshAlerts, POLL_INTERVAL_MS);
}

init();
