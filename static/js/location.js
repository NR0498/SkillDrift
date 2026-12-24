// Offline browser location detection (IANA timezone + optional GPS centroid lookup).
// Makes zero third-party network requests so CSP stays strict and user privacy is preserved.

const TIMEZONE_TO_LOCATION = {
  "Asia/Kolkata": "India",
  "Asia/Calcutta": "India",
  "America/New_York": "United States",
  "America/Chicago": "United States",
  "America/Denver": "United States",
  "America/Los_Angeles": "United States",
  "America/Phoenix": "United States",
  "America/Anchorage": "United States",
  "Pacific/Honolulu": "United States",
  "America/Detroit": "United States",
  "America/Indiana/Indianapolis": "United States",
  "Europe/London": "United Kingdom",
  "Europe/Berlin": "Germany",
  "Europe/Munich": "Germany",
  "Europe/Paris": "France",
  "Europe/Amsterdam": "Netherlands",
  "Europe/Madrid": "Spain",
  "Europe/Dublin": "Ireland",
  "Europe/Warsaw": "Poland",
  "Europe/Zurich": "Switzerland",
  "Europe/Stockholm": "Sweden",
  "Europe/Vienna": "Europe",
  "Europe/Brussels": "Europe",
  "Europe/Rome": "Europe",
  "Europe/Lisbon": "Europe",
  "Europe/Prague": "Europe",
  "America/Toronto": "Canada",
  "America/Vancouver": "Canada",
  "America/Montreal": "Canada",
  "America/Edmonton": "Canada",
  "America/Winnipeg": "Canada",
  "America/Halifax": "Canada",
  "Australia/Sydney": "Australia",
  "Australia/Melbourne": "Australia",
  "Australia/Brisbane": "Australia",
  "Australia/Perth": "Australia",
  "Australia/Adelaide": "Australia",
  "Asia/Singapore": "Singapore",
  "Asia/Tokyo": "Japan",
  "America/Sao_Paulo": "Brazil",
};

// Approximate bounding boxes / centroids for offline GPS -> country/region mapping.
const REGION_CENTROIDS = [
  { name: "India", lat: 20.59, lon: 78.96, maxDist: 20 },
  { name: "United States", lat: 39.83, lon: -98.58, maxDist: 28 },
  { name: "Canada", lat: 56.13, lon: -106.35, maxDist: 28 },
  { name: "United Kingdom", lat: 54.5, lon: -2.5, maxDist: 7 },
  { name: "Ireland", lat: 53.35, lon: -7.7, maxDist: 4 },
  { name: "Germany", lat: 51.16, lon: 10.45, maxDist: 6 },
  { name: "France", lat: 46.23, lon: 2.21, maxDist: 6.5 },
  { name: "Netherlands", lat: 52.13, lon: 5.29, maxDist: 3 },
  { name: "Spain", lat: 40.46, lon: -3.75, maxDist: 6.5 },
  { name: "Poland", lat: 51.92, lon: 19.15, maxDist: 6 },
  { name: "Switzerland", lat: 46.82, lon: 8.23, maxDist: 3 },
  { name: "Sweden", lat: 60.13, lon: 18.64, maxDist: 8 },
  { name: "Europe", lat: 48.5, lon: 13.0, maxDist: 18 },
  { name: "Australia", lat: -25.27, lon: 133.78, maxDist: 25 },
  { name: "Singapore", lat: 1.35, lon: 103.82, maxDist: 4 },
  { name: "Japan", lat: 36.2, lon: 138.25, maxDist: 10 },
  { name: "Brazil", lat: -14.24, lon: -51.93, maxDist: 22 },
];

export function detectTimezoneLocation() {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    if (TIMEZONE_TO_LOCATION[tz]) {
      return { location: TIMEZONE_TO_LOCATION[tz], source: "timezone", timezone: tz };
    }
    if (tz.startsWith("Europe/")) {
      return { location: "Europe", source: "timezone", timezone: tz };
    }
    if (tz.startsWith("Australia/")) {
      return { location: "Australia", source: "timezone", timezone: tz };
    }
    if (tz.startsWith("America/")) {
      return { location: "United States", source: "timezone", timezone: tz };
    }
    return { location: "", source: "none", timezone: tz };
  } catch {
    return { location: "", source: "none", timezone: "" };
  }
}

export function coordsToRegion(lat, lon) {
  let best = null;
  let bestDist = Infinity;
  for (const region of REGION_CENTROIDS) {
    const dLat = lat - region.lat;
    const dLon = lon - region.lon;
    const dist = Math.hypot(dLat, dLon);
    if (dist <= region.maxDist && dist < bestDist) {
      bestDist = dist;
      best = region.name;
    }
  }
  return best || "Worldwide";
}

export function detectBrowserLocation() {
  const tzFallback = detectTimezoneLocation();
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    return Promise.resolve(tzFallback);
  }
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const region = coordsToRegion(position.coords.latitude, position.coords.longitude);
        resolve({ location: region, source: "geolocation" });
      },
      () => {
        resolve(tzFallback);
      },
      { enableHighAccuracy: false, timeout: 6000, maximumAge: 600_000 }
    );
  });
}
