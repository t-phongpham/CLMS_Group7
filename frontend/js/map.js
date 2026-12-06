const ZONE_COLORS = {
  INSIDE: "#15803d",
  OUTSIDE: "#dc2626",
  UNKNOWN: "#94a3b8",
};

const ClmsMap = {
  map: null,
  zoneLayer: null,
  deviceLayer: null,
  previewLayer: null,
  zoneCircles: new Map(),
  clickHandler: null,

  init(elementId) {
    if (!window.L) return false;
    this.map = L.map(elementId, { zoomControl: true, attributionControl: true }).setView([10.772, 106.6595], 16);
    this.addTiles();
    this.zoneLayer = L.layerGroup().addTo(this.map);
    this.deviceLayer = L.layerGroup().addTo(this.map);
    this.previewLayer = L.layerGroup().addTo(this.map);
    this.map.on("click", (event) => {
      if (this.clickHandler) this.clickHandler(event.latlng.lat, event.latlng.lng);
    });
    return true;
  },

  addTiles() {
    const primary = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 19, attribution: "Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors" },
    ).addTo(this.map);
    let failures = 0;
    primary.on("tileerror", () => {
      failures += 1;
      if (failures !== 4) return;
      this.map.removeLayer(primary);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(this.map);
    });
  },

  get ready() {
    return this.map !== null;
  },

  invalidate() {
    if (this.ready) this.map.invalidateSize();
  },

  renderZones(zones, statusByZone) {
    if (!this.ready) return;
    this.zoneLayer.clearLayers();
    this.zoneCircles.clear();
    for (const zone of zones) {
      const status = statusByZone.get(zone.id);
      const state = zone.is_active && status ? status.confirmed_state : "UNKNOWN";
      const color = ZONE_COLORS[state] || ZONE_COLORS.UNKNOWN;
      const circle = L.circle([zone.center_latitude, zone.center_longitude], {
        radius: zone.radius_m,
        color,
        weight: 2,
        fillColor: color,
        fillOpacity: zone.is_active ? 0.12 : 0.04,
        dashArray: zone.is_active ? null : "6 6",
      });
      const label = `${Ui.escape(zone.name)}${zone.is_active ? "" : " (paused)"}`;
      circle.bindTooltip(label, { direction: "top", sticky: true });
      circle.addTo(this.zoneLayer);
      this.zoneCircles.set(zone.id, circle);
    }
  },

  renderDevice(lastFix, { stale, sos }) {
    if (!this.ready) return;
    this.deviceLayer.clearLayers();
    if (!lastFix) return;
    const position = [lastFix.latitude, lastFix.longitude];
    if (lastFix.accuracy_m) {
      L.circle(position, {
        radius: lastFix.accuracy_m,
        color: "#4f46e5",
        weight: 1,
        fillColor: "#4f46e5",
        fillOpacity: 0.1,
        interactive: false,
      }).addTo(this.deviceLayer);
    }
    const classes = ["device-marker", stale ? "stale" : "", sos ? "sos" : ""].join(" ").trim();
    const icon = L.divIcon({ className: "", html: `<div class="${classes}" style="width:18px;height:18px"></div>`, iconSize: [18, 18], iconAnchor: [9, 9] });
    L.marker(position, { icon, keyboard: false })
      .bindTooltip(`Fix ${Ui.escape(lastFix.fix_id)} · ${Ui.escape(Ui.clock(lastFix.timestamp))}`, { direction: "top" })
      .addTo(this.deviceLayer);
  },

  fit(zones, lastFix) {
    if (!this.ready) return;
    let bounds = null;
    for (const zone of zones) {
      const circle = this.zoneCircles.get(zone.id);
      if (!circle) continue;
      const zoneBounds = circle.getBounds();
      bounds = bounds ? bounds.extend(zoneBounds) : L.latLngBounds(zoneBounds.getSouthWest(), zoneBounds.getNorthEast());
    }
    if (lastFix) {
      const point = L.latLng(lastFix.latitude, lastFix.longitude);
      bounds = bounds ? bounds.extend(point) : L.latLngBounds(point, point);
    }
    if (bounds) this.map.fitBounds(bounds, { padding: [36, 36], maxZoom: 17 });
  },

  focusZone(zoneId) {
    const circle = this.zoneCircles.get(zoneId);
    if (!circle) return;
    this.map.fitBounds(circle.getBounds(), { padding: [48, 48], maxZoom: 18 });
    circle.openTooltip();
  },

  setPicking(enabled, handler) {
    if (!this.ready) return;
    this.clickHandler = enabled ? handler : null;
    this.map.getContainer().classList.toggle("picking", enabled);
  },

  showPreview(latitude, longitude, radius) {
    if (!this.ready) return;
    this.previewLayer.clearLayers();
    L.circle([latitude, longitude], {
      radius,
      color: "#4f46e5",
      weight: 2,
      dashArray: "4 6",
      fillColor: "#4f46e5",
      fillOpacity: 0.08,
      interactive: false,
    }).addTo(this.previewLayer);
  },

  clearPreview() {
    if (this.ready) this.previewLayer.clearLayers();
  },
};
