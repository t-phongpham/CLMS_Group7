const POLL_INTERVAL_MS = 3000;
const ZONE_REFRESH_MS = 15000;
const STALE_AFTER_SECONDS = 60;
const DISMISSED_KEY = "clms_dismissed_alerts";
const DEVICE_KEY = "clms_device";

const ALERT_LABELS = {
  GEOFENCE_EXIT: "Left Safe Zone",
  GEOFENCE_ENTER: "Entered Safe Zone",
  DEVICE_OFFLINE: "Device offline",
  STALE_LOCATION: "Location is stale",
  LOCATION_UNCERTAIN: "Location uncertain",
  LOW_BATTERY: "Low battery",
  SOS: "SOS",
};

const SEVERITY_TONES = { CRITICAL: "danger", WARNING: "warning", INFO: "info" };
const SEVERITY_ICONS = { CRITICAL: "!", WARNING: "!", INFO: "i" };
const STATE_PILLS = { INSIDE: "pill-ok", OUTSIDE: "pill-danger", UNKNOWN: "pill-neutral" };
const QUALITY_NOTES = {
  MISSING_ACCURACY: "Latest fix has no accuracy estimate, so it cannot confirm a transition.",
  POOR_ACCURACY: "Latest fix accuracy is too coarse to confirm a transition.",
  INVALID: "Latest fix was rejected as invalid.",
  STALE: "Latest fix was too old to use.",
  FUTURE: "Latest fix had a timestamp in the future.",
};

const state = {
  me: null,
  devices: [],
  deviceId: null,
  role: null,
  status: null,
  zones: [],
  alerts: [],
  filter: "open",
  clockOffsetMs: 0,
  editingZoneId: null,
  picking: false,
  modalQueue: [],
  modalAlert: null,
  dismissed: new Set(JSON.parse(sessionStorage.getItem(DISMISSED_KEY) || "[]")),
  fitted: false,
  pollTimer: null,
  lastZoneRefresh: 0,
  online: null,
};

const $ = (id) => document.getElementById(id);

function deviceUrl(suffix = "") {
  return `/api/v1/devices/${encodeURIComponent(state.deviceId)}${suffix}`;
}

function isOwner() {
  return state.role === "owner";
}

function serverNow() {
  return Date.now() + state.clockOffsetMs;
}

function secondsSince(timestamp) {
  return (serverNow() - new Date(timestamp).getTime()) / 1000;
}

function lastFixAge() {
  const lastFix = state.status && state.status.last_fix;
  return lastFix ? secondsSince(lastFix.timestamp) : null;
}

function statusByZone() {
  return new Map((state.status ? state.status.zones : []).map((zone) => [zone.zone_id, zone]));
}

function setConnection(online, detail) {
  const badge = $("connection");
  badge.classList.toggle("live", online);
  badge.classList.toggle("offline", !online);
  $("connection-text").textContent = detail;
  if (state.online === true && !online) Ui.toast("Lost connection to the CLMS server. Retrying.", "error");
  if (state.online === false && online) Ui.toast("Connection restored.", "success");
  state.online = online;
}

function renderHeader() {
  $("user-name").textContent = state.me ? state.me.name : "Guardian";
  $("user-avatar").textContent = Ui.initials(state.me && state.me.name);
  const roleBadge = $("user-role");
  roleBadge.textContent = state.role || "";
  roleBadge.classList.toggle("viewer", state.role === "viewer");
  const picker = $("device-picker");
  picker.hidden = state.devices.length < 2;
  $("device-select").innerHTML = state.devices
    .map((device) => `<option value="${Ui.escape(device.id)}"${device.id === state.deviceId ? " selected" : ""}>${Ui.escape(device.name)} (${Ui.escape(device.id)})</option>`)
    .join("");
}

function renderSafetyStat() {
  const card = $("stat-safety");
  const status = state.status;
  if (!status) return;
  const lastFix = status.last_fix;
  const inside = status.zones.filter((zone) => zone.confirmed_state === "INSIDE");
  const outside = status.zones.filter((zone) => zone.confirmed_state === "OUTSIDE");
  let value = "Waiting for data";
  let sub = "States are confirmed after two usable GPS fixes.";
  let tone = "info";
  if (!status.device.is_active) {
    value = "Device inactive";
    sub = "Location fixes from this device are ignored.";
    tone = "warning";
  } else if (lastFix && lastFix.sos) {
    value = "SOS reported";
    sub = "The device sent an SOS flag with its latest fix.";
    tone = "danger";
  } else if (status.zones.length === 0) {
    value = "No active zones";
    sub = "Add a Safe Zone to start monitoring.";
    tone = "warning";
  } else if (inside.length > 0) {
    value = "In a Safe Zone";
    sub = inside.map((zone) => zone.zone_name).join(", ");
    tone = "ok";
  } else if (outside.length > 0 && outside.length === status.zones.length) {
    value = "Outside all zones";
    sub = `Left ${outside.map((zone) => zone.zone_name).join(", ")}`;
    tone = "danger";
  }
  $("stat-safety-value").textContent = value;
  $("stat-safety-sub").textContent = sub;
  Ui.setTone(card, tone);
}

function renderFixStat() {
  const card = $("stat-fix");
  const lastFix = state.status && state.status.last_fix;
  if (!lastFix) {
    $("stat-fix-value").textContent = "No data yet";
    $("stat-fix-sub").textContent = "Waiting for the device to report.";
    Ui.setTone(card, "warning");
    return;
  }
  const age = lastFixAge();
  const stale = age > STALE_AFTER_SECONDS;
  $("stat-fix-value").textContent = Ui.timeAgo(age);
  $("stat-fix-sub").textContent = stale
    ? `No fresh location since ${Ui.clock(lastFix.timestamp)}`
    : `Fix ${lastFix.fix_id} at ${Ui.clock(lastFix.timestamp)}`;
  Ui.setTone(card, stale ? "warning" : "ok");
}

function renderBatteryStat() {
  const card = $("stat-battery");
  const lastFix = state.status && state.status.last_fix;
  const bar = $("stat-battery-bar");
  const battery = lastFix ? lastFix.battery : null;
  if (battery === null || battery === undefined) {
    $("stat-battery-value").textContent = "Unknown";
    bar.style.width = "0";
    Ui.setTone(card, null);
    return;
  }
  $("stat-battery-value").textContent = `${Math.round(battery)}%`;
  bar.style.width = `${Math.max(0, Math.min(100, battery))}%`;
  bar.classList.toggle("low", battery <= 20);
  bar.classList.toggle("mid", battery > 20 && battery <= 50);
  Ui.setTone(card, battery <= 20 ? "danger" : battery <= 50 ? "warning" : "ok");
}

function renderAlertStat() {
  const open = state.alerts.filter((alert) => !alert.acknowledged);
  $("stat-alerts-value").textContent = String(open.length);
  const critical = open.filter((alert) => alert.severity !== "INFO").length;
  $("stat-alerts-sub").textContent = open.length === 0
    ? "Everything is acknowledged."
    : `${critical} need attention, ${open.length - critical} informational`;
  Ui.setTone($("stat-alerts"), open.length === 0 ? "ok" : critical > 0 ? "danger" : "info");
  document.title = open.length > 0 ? `(${open.length}) CLMS · Guardian Dashboard` : "CLMS · Guardian Dashboard";
}

function renderZoneStatus() {
  const list = $("zone-status-list");
  const zones = state.status ? state.status.zones : [];
  if (zones.length === 0) {
    list.innerHTML = '<li class="empty">No active Safe Zones for this device.</li>';
    return;
  }
  list.innerHTML = zones.map((zone) => {
    const distance = zone.evaluation ? `${Ui.distance(zone.evaluation.distance_m)} from center` : "No usable fix yet";
    const pending = zone.pending_state
      ? `<span>Confirming ${Ui.escape(zone.pending_state.toLowerCase())} (${zone.pending_count} fix${zone.pending_count === 1 ? "" : "es"})</span>`
      : "";
    const note = QUALITY_NOTES[zone.observation_quality];
    return `
      <li class="status-item">
        <header>
          <strong>${Ui.escape(zone.zone_name)}</strong>
          <span class="pill ${STATE_PILLS[zone.confirmed_state] || "pill-neutral"}">${Ui.escape(zone.confirmed_state)}</span>
        </header>
        <div class="status-meta">
          <span>${Ui.escape(distance)}</span>
          <span>Radius ${Ui.escape(Ui.distance(zone.radius_m))}</span>
          ${pending}
        </div>
        ${note ? `<div class="status-note">${Ui.escape(note)}</div>` : ""}
      </li>`;
  }).join("");
}

function renderDeviceCard() {
  const status = state.status;
  if (!status) return;
  const device = status.device;
  const lastFix = status.last_fix;
  $("device-sub").textContent = `${device.name} · ${device.device_type}`;
  const pill = $("device-state");
  const age = lastFixAge();
  if (!device.is_active) {
    pill.className = "pill pill-neutral";
    pill.textContent = "Inactive";
  } else if (!lastFix) {
    pill.className = "pill pill-warning";
    pill.textContent = "No signal";
  } else if (age > STALE_AFTER_SECONDS) {
    pill.className = "pill pill-warning";
    pill.textContent = "Stale";
  } else {
    pill.className = "pill pill-ok";
    pill.textContent = "Reporting";
  }
  const rows = [
    ["Device ID", device.id],
    ["Your access", state.role],
  ];
  if (lastFix) {
    rows.push(
      ["Position", `${Ui.coordinate(lastFix.latitude)}, ${Ui.coordinate(lastFix.longitude)}`],
      ["Accuracy", lastFix.accuracy_m === null ? "Not reported" : `± ${Ui.distance(lastFix.accuracy_m)}`],
      ["Measured", Ui.dateTime(lastFix.timestamp)],
      ["Received", Ui.dateTime(lastFix.received_at)],
      ["Fix ID", lastFix.fix_id],
    );
  }
  $("device-details").innerHTML = rows
    .map(([label, value]) => `<dt>${Ui.escape(label)}</dt><dd>${Ui.escape(value)}</dd>`)
    .join("");
}

function zoneTone(zone, status) {
  if (!zone.is_active || !status) return "";
  if (status.confirmed_state === "INSIDE") return "ok";
  if (status.confirmed_state === "OUTSIDE") return "danger";
  return "";
}

function renderZoneDots() {
  const statuses = statusByZone();
  document.querySelectorAll("#zone-list .zone-item").forEach((item) => {
    const zone = state.zones.find((candidate) => candidate.id === item.dataset.zoneId);
    if (zone) item.querySelector(".zone-dot").className = `zone-dot ${zoneTone(zone, statuses.get(zone.id))}`.trim();
  });
}

function renderZones() {
  const list = $("zone-list");
  const statuses = statusByZone();
  const active = state.zones.filter((zone) => zone.is_active).length;
  $("zones-sub").textContent = state.zones.length === 0
    ? "No Safe Zones yet."
    : `${active} active of ${state.zones.length}. Click a zone to show it on the map.`;
  if (state.zones.length === 0) {
    list.innerHTML = `<li class="empty">${isOwner() ? "Create the first Safe Zone below." : "The device owner has not created any Safe Zones."}</li>`;
  } else {
    list.innerHTML = state.zones.map((zone) => {
      const tone = zoneTone(zone, statuses.get(zone.id));
      const actions = isOwner()
        ? `<div class="zone-actions">
            <label class="switch" title="${zone.is_active ? "Pause monitoring" : "Resume monitoring"}">
              <input type="checkbox" data-action="toggle" data-zone-id="${Ui.escape(zone.id)}" ${zone.is_active ? "checked" : ""} />
              <span></span>
            </label>
            <button type="button" class="btn btn-ghost btn-sm" data-action="edit" data-zone-id="${Ui.escape(zone.id)}">Edit</button>
            <button type="button" class="btn btn-ghost btn-sm" data-action="remove" data-zone-id="${Ui.escape(zone.id)}">Remove</button>
          </div>`
        : `<span class="pill ${zone.is_active ? "pill-info" : "pill-neutral"}">${zone.is_active ? "Active" : "Paused"}</span>`;
      return `
        <li class="zone-item${zone.is_active ? "" : " inactive"}${zone.id === state.editingZoneId ? " editing" : ""}" data-zone-id="${Ui.escape(zone.id)}">
          <span class="zone-dot ${tone}"></span>
          <div class="zone-info">
            <span class="zone-name">${Ui.escape(zone.name)}${zone.is_active ? "" : " · paused"}</span>
            <span class="zone-detail">r ${Ui.escape(Ui.distance(zone.radius_m))} · ${Ui.coordinate(zone.center_latitude)}, ${Ui.coordinate(zone.center_longitude)}</span>
          </div>
          ${actions}
        </li>`;
    }).join("");
  }
  $("zone-form").hidden = !isOwner();
  $("viewer-note").hidden = isOwner();
}

function renderAlerts() {
  const list = $("alert-list");
  const visible = state.alerts
    .filter((alert) => state.filter === "all" || !alert.acknowledged)
    .slice()
    .reverse();
  $("alerts-sub").textContent = `${state.alerts.length} in this session`;
  if (visible.length === 0) {
    list.innerHTML = `<li class="empty">${state.filter === "open" ? "No open alerts. You are all caught up." : "No alerts yet."}</li>`;
    return;
  }
  list.innerHTML = visible.map((alert) => {
    const tone = SEVERITY_TONES[alert.severity] || "info";
    const title = `${ALERT_LABELS[alert.event_type] || alert.event_type}${alert.zone_name ? ` · ${alert.zone_name}` : ""}`;
    const by = alert.acknowledged_by === (state.me && state.me.id) ? "you" : "another guardian";
    const footerRight = alert.acknowledged
      ? `<span class="ack-done">Acknowledged by ${Ui.escape(by)} ${Ui.escape(Ui.clock(alert.acknowledged_at))}</span>`
      : `<button type="button" class="btn btn-secondary btn-sm" data-action="ack" data-event-id="${Ui.escape(alert.event_id)}">Acknowledge</button>`;
    return `
      <li class="alert-item${alert.acknowledged ? " acknowledged" : ""}">
        <span class="alert-icon tone-${tone}">${SEVERITY_ICONS[alert.severity] || "i"}</span>
        <div class="alert-body">
          <div class="alert-title"><strong>${Ui.escape(title)}</strong><span class="pill pill-${tone === "danger" ? "danger" : tone === "warning" ? "warning" : "info"}">${Ui.escape(alert.severity)}</span></div>
          <span class="alert-message">${Ui.escape(alert.message)}</span>
          <div class="alert-footer"><span data-ago="${Ui.escape(alert.timestamp)}">${Ui.escape(Ui.clock(alert.timestamp))} · ${Ui.escape(Ui.timeAgo(secondsSince(alert.timestamp)))}</span>${footerRight}</div>
        </div>
      </li>`;
  }).join("");
}

function renderMap() {
  if (!ClmsMap.ready) return;
  const lastFix = state.status && state.status.last_fix;
  ClmsMap.renderZones(state.zones, statusByZone());
  ClmsMap.renderDevice(lastFix, { stale: lastFixAge() > STALE_AFTER_SECONDS, sos: Boolean(lastFix && lastFix.sos) });
  if (!state.fitted && (state.zones.length > 0 || lastFix)) {
    ClmsMap.fit(state.zones, lastFix);
    state.fitted = true;
  }
}

function renderLive() {
  renderSafetyStat();
  renderFixStat();
  renderBatteryStat();
  renderAlertStat();
  renderZoneStatus();
  renderZoneDots();
  renderDeviceCard();
  renderAlerts();
  renderMap();
}

function tick() {
  if (!state.status) return;
  renderFixStat();
  document.querySelectorAll("[data-ago]").forEach((element) => {
    const timestamp = element.dataset.ago;
    element.textContent = `${Ui.clock(timestamp)} · ${Ui.timeAgo(secondsSince(timestamp))}`;
  });
}

function queuePopups() {
  const queued = new Set(state.modalQueue.map((alert) => alert.event_id));
  if (state.modalAlert) queued.add(state.modalAlert.event_id);
  for (const alert of state.alerts) {
    if (!alert.acknowledged && !state.dismissed.has(alert.event_id) && !queued.has(alert.event_id)) {
      state.modalQueue.push(alert);
    }
  }
  state.modalQueue = state.modalQueue.filter((queuedAlert) => {
    const current = state.alerts.find((alert) => alert.event_id === queuedAlert.event_id);
    return current && !current.acknowledged;
  });
  showNextPopup();
}

function showNextPopup() {
  if (state.modalAlert || state.modalQueue.length === 0) return;
  const alert = state.modalQueue.shift();
  state.modalAlert = alert;
  const tone = SEVERITY_TONES[alert.severity] || "info";
  const icon = $("modal-icon");
  icon.className = `modal-icon tone-${tone}`;
  icon.textContent = SEVERITY_ICONS[alert.severity] || "i";
  $("modal-kicker").textContent = `${alert.severity} alert`;
  $("modal-title").textContent = `${ALERT_LABELS[alert.event_type] || alert.event_type}${alert.zone_name ? `: ${alert.zone_name}` : ""}`;
  $("modal-message").textContent = alert.message;
  $("modal-meta").textContent = `Measured at ${Ui.dateTime(alert.timestamp)}`;
  $("modal-error").hidden = true;
  $("modal-queue").textContent = state.modalQueue.length > 0 ? `${state.modalQueue.length} more waiting` : "";
  const ack = $("modal-ack");
  ack.disabled = false;
  ack.textContent = "Acknowledge";
  $("alert-modal").hidden = false;
  ack.focus();
}

function closePopup() {
  $("alert-modal").hidden = true;
  state.modalAlert = null;
  setTimeout(showNextPopup, 200);
}

async function acknowledge(eventId) {
  await Api.request(deviceUrl(`/alerts/${encodeURIComponent(eventId)}/acknowledgment`), { method: "POST" });
  const alert = state.alerts.find((item) => item.event_id === eventId);
  if (alert) {
    alert.acknowledged = true;
    alert.acknowledged_at = new Date(serverNow()).toISOString();
    alert.acknowledged_by = state.me && state.me.id;
  }
  renderAlerts();
  renderAlertStat();
}

async function refreshZones() {
  state.zones = await Api.request(deviceUrl("/safe-zones"));
  state.lastZoneRefresh = Date.now();
  renderZones();
  renderMap();
}

async function poll() {
  const deviceId = state.deviceId;
  try {
    const startedAt = Date.now();
    const [status, alerts] = await Promise.all([
      Api.request(deviceUrl("/status")),
      Api.request(deviceUrl("/alerts")),
    ]);
    if (deviceId !== state.deviceId) return;
    if (status.server_time) {
      const roundTrip = Date.now() - startedAt;
      state.clockOffsetMs = new Date(status.server_time).getTime() - (startedAt + roundTrip / 2);
    }
    const roleChanged = state.role !== status.role;
    state.status = status;
    state.role = status.role;
    state.alerts = alerts;
    if (roleChanged) {
      renderHeader();
      renderZones();
    }
    if (Date.now() - state.lastZoneRefresh > ZONE_REFRESH_MS) await refreshZones();
    renderLive();
    queuePopups();
    setConnection(true, `Live · ${Ui.clock(Date.now())}`);
  } catch (error) {
    if (error.status === 403 || error.status === 404) {
      Ui.toast(error.message, "error");
    }
    setConnection(false, "Offline");
  } finally {
    if (deviceId === state.deviceId) {
      clearTimeout(state.pollTimer);
      state.pollTimer = setTimeout(poll, POLL_INTERVAL_MS);
    }
  }
}

function zoneFormValues() {
  const name = $("zone-name").value.trim();
  const latitude = Number($("zone-lat").value);
  const longitude = Number($("zone-lon").value);
  const radius = Number($("zone-radius").value);
  const errors = [];
  const flag = (id, invalid) => $(id).setAttribute("aria-invalid", String(invalid));
  flag("zone-name", !name);
  flag("zone-lat", $("zone-lat").value === "" || !(latitude >= -90 && latitude <= 90));
  flag("zone-lon", $("zone-lon").value === "" || !(longitude >= -180 && longitude <= 180));
  flag("zone-radius", !(radius > 0));
  if (!name) errors.push("Enter a name.");
  if ($("zone-lat").value === "" || !(latitude >= -90 && latitude <= 90)) errors.push("Latitude must be between -90 and 90.");
  if ($("zone-lon").value === "" || !(longitude >= -180 && longitude <= 180)) errors.push("Longitude must be between -180 and 180.");
  if (!(radius > 0)) errors.push("Radius must be greater than 0 m.");
  return { errors, values: { name, center_latitude: latitude, center_longitude: longitude, radius_m: radius } };
}

function showZoneError(message) {
  $("zone-error").textContent = message;
  $("zone-error").hidden = !message;
}

function updatePreview() {
  const latitude = Number($("zone-lat").value);
  const longitude = Number($("zone-lon").value);
  const radius = Number($("zone-radius").value);
  if ($("zone-lat").value !== "" && $("zone-lon").value !== "" && radius > 0 && Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180) {
    ClmsMap.showPreview(latitude, longitude, radius);
  } else {
    ClmsMap.clearPreview();
  }
}

function setPicking(enabled) {
  state.picking = enabled && ClmsMap.ready;
  $("pick-banner").hidden = !state.picking;
  $("pick-on-map").classList.toggle("active", state.picking);
  ClmsMap.setPicking(state.picking, (latitude, longitude) => {
    $("zone-lat").value = latitude.toFixed(6);
    $("zone-lon").value = longitude.toFixed(6);
    setPicking(false);
    updatePreview();
    $("zone-name").focus();
  });
}

function resetZoneForm() {
  state.editingZoneId = null;
  $("zone-form").reset();
  $("zone-radius").value = "150";
  $("zone-form-title").textContent = "Add a Safe Zone";
  $("zone-submit").textContent = "Add Safe Zone";
  $("zone-cancel").hidden = true;
  ["zone-name", "zone-lat", "zone-lon", "zone-radius"].forEach((id) => $(id).removeAttribute("aria-invalid"));
  showZoneError("");
  setPicking(false);
  ClmsMap.clearPreview();
  renderZones();
}

function startEditing(zone) {
  state.editingZoneId = zone.id;
  $("zone-name").value = zone.name;
  $("zone-lat").value = zone.center_latitude;
  $("zone-lon").value = zone.center_longitude;
  $("zone-radius").value = zone.radius_m;
  $("zone-form-title").textContent = `Edit ${zone.name}`;
  $("zone-submit").textContent = "Save changes";
  $("zone-cancel").hidden = false;
  showZoneError("");
  updatePreview();
  renderZones();
  $("zone-form").scrollIntoView({ behavior: "smooth", block: "center" });
  $("zone-name").focus();
}

async function submitZone(event) {
  event.preventDefault();
  const { errors, values } = zoneFormValues();
  if (errors.length > 0) {
    showZoneError(errors.join(" "));
    return;
  }
  const submit = $("zone-submit");
  submit.disabled = true;
  try {
    if (state.editingZoneId) {
      await Api.request(deviceUrl(`/safe-zones/${encodeURIComponent(state.editingZoneId)}`), { method: "PATCH", body: values });
      Ui.toast(`Saved ${values.name}. Its state restarts from unknown.`, "success");
    } else {
      await Api.request(deviceUrl("/safe-zones"), { method: "POST", body: { device_id: state.deviceId, ...values } });
      Ui.toast(`Created ${values.name}.`, "success");
    }
    resetZoneForm();
    await refreshZones();
    poll();
  } catch (error) {
    showZoneError(error.message);
  } finally {
    submit.disabled = false;
  }
}

async function handleZoneListClick(event) {
  const target = event.target.closest("[data-action]");
  const row = event.target.closest(".zone-item");
  if (!row) return;
  const zone = state.zones.find((item) => item.id === row.dataset.zoneId);
  if (!zone) return;
  if (!target) {
    ClmsMap.focusZone(zone.id);
    return;
  }
  const action = target.dataset.action;
  if (action === "edit") {
    startEditing(zone);
  } else if (action === "remove") {
    if (target.dataset.confirm !== "1") {
      target.dataset.confirm = "1";
      target.textContent = "Confirm";
      target.classList.add("btn-danger");
      setTimeout(() => {
        if (!target.isConnected) return;
        target.dataset.confirm = "";
        target.textContent = "Remove";
        target.classList.remove("btn-danger");
      }, 3000);
      return;
    }
    target.disabled = true;
    try {
      await Api.request(deviceUrl(`/safe-zones/${encodeURIComponent(zone.id)}`), { method: "DELETE" });
      Ui.toast(`Removed ${zone.name}.`, "success");
      if (state.editingZoneId === zone.id) resetZoneForm();
      await refreshZones();
      poll();
    } catch (error) {
      Ui.toast(error.message, "error");
      target.disabled = false;
    }
  }
}

async function handleZoneToggle(event) {
  const input = event.target;
  if (input.dataset.action !== "toggle") return;
  const zone = state.zones.find((item) => item.id === input.dataset.zoneId);
  if (!zone) return;
  input.disabled = true;
  try {
    await Api.request(deviceUrl(`/safe-zones/${encodeURIComponent(zone.id)}`), { method: "PATCH", body: { is_active: input.checked } });
    Ui.toast(`${zone.name} ${input.checked ? "resumed" : "paused"}.`, "success");
    await refreshZones();
    poll();
  } catch (error) {
    input.checked = !input.checked;
    input.disabled = false;
    Ui.toast(error.message, "error");
  }
}

async function handleAlertClick(event) {
  const button = event.target.closest("[data-action='ack']");
  if (!button) return;
  button.disabled = true;
  button.textContent = "Saving";
  try {
    await acknowledge(button.dataset.eventId);
    Ui.toast("Alert acknowledged.", "success");
  } catch (error) {
    button.disabled = false;
    button.textContent = "Retry";
    Ui.toast(error.message, "error");
  }
}

function bindEvents() {
  $("logout-button").addEventListener("click", () => {
    Api.clearToken();
    window.location.replace("index.html");
  });

  $("device-select").addEventListener("change", (event) => selectDevice(event.target.value));

  $("recenter-button").addEventListener("click", () => {
    ClmsMap.fit(state.zones, state.status && state.status.last_fix);
  });

  $("pick-on-map").addEventListener("click", () => {
    if (!ClmsMap.ready) {
      Ui.toast("The map is unavailable, so enter the coordinates manually.", "error");
      return;
    }
    setPicking(!state.picking);
    if (state.picking) $("map").scrollIntoView({ behavior: "smooth", block: "center" });
  });
  $("pick-cancel").addEventListener("click", () => setPicking(false));
  ["zone-lat", "zone-lon", "zone-radius"].forEach((id) => $(id).addEventListener("input", updatePreview));
  $("zone-form").addEventListener("submit", submitZone);
  $("zone-cancel").addEventListener("click", resetZoneForm);
  $("zone-list").addEventListener("click", handleZoneListClick);
  $("zone-list").addEventListener("change", handleZoneToggle);
  $("alert-list").addEventListener("click", handleAlertClick);

  document.querySelectorAll(".segmented button").forEach((button) => {
    button.addEventListener("click", () => {
      state.filter = button.dataset.filter;
      document.querySelectorAll(".segmented button").forEach((item) => item.classList.toggle("active", item === button));
      renderAlerts();
    });
  });

  $("modal-ack").addEventListener("click", async () => {
    const alert = state.modalAlert;
    if (!alert) return;
    const ack = $("modal-ack");
    ack.disabled = true;
    ack.textContent = "Saving";
    try {
      await acknowledge(alert.event_id);
      closePopup();
    } catch (error) {
      $("modal-error").textContent = error.message;
      $("modal-error").hidden = false;
      ack.disabled = false;
      ack.textContent = "Retry";
    }
  });

  $("modal-later").addEventListener("click", () => {
    if (state.modalAlert) {
      state.dismissed.add(state.modalAlert.event_id);
      sessionStorage.setItem(DISMISSED_KEY, JSON.stringify([...state.dismissed]));
    }
    closePopup();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.picking) setPicking(false);
  });
}

async function selectDevice(deviceId) {
  const device = state.devices.find((item) => item.id === deviceId) || state.devices[0];
  state.deviceId = device.id;
  state.role = device.role;
  state.status = null;
  state.zones = [];
  state.alerts = [];
  state.fitted = false;
  state.modalQueue = [];
  state.lastZoneRefresh = 0;
  localStorage.setItem(DEVICE_KEY, device.id);
  clearTimeout(state.pollTimer);
  resetZoneForm();
  renderHeader();
  await poll();
}

async function init() {
  if (!Api.getToken()) {
    window.location.replace("index.html");
    return;
  }
  bindEvents();
  const mapReady = ClmsMap.init("map");
  $("map").hidden = !mapReady;
  $("map-fallback").hidden = mapReady;
  $("pick-on-map").disabled = !mapReady;
  try {
    const [me, devices] = await Promise.all([Api.request("/api/v1/me"), Api.request("/api/v1/me/devices")]);
    state.me = me;
    state.devices = devices;
  } catch (error) {
    setConnection(false, "Offline");
    Ui.toast(error.message, "error", 8000);
    return;
  }
  if (state.devices.length === 0) {
    renderHeader();
    $("stat-safety-value").textContent = "No devices";
    $("stat-safety-sub").textContent = "No device is linked to this guardian account.";
    $("zone-form").hidden = true;
    setConnection(true, "Live");
    return;
  }
  setInterval(tick, 1000);
  await selectDevice(localStorage.getItem(DEVICE_KEY));
}

init();
