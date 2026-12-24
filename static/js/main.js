import { requestJson } from "./api.js";
import { DEMO_DATA } from "./demo-data.js";
import { detectBrowserLocation, detectTimezoneLocation } from "./location.js";
import { createInitialState, readUrlParams, syncUrl, updateDocumentMeta } from "./state.js";
import {
  populateCompareSelectors,
  renderComparison,
  renderLoadingSkeletons,
  renderSearchResults,
  renderSearchSkeletons,
  renderSkillDetail,
  renderStats,
  renderSystemStatus,
  renderTrends,
  SEARCH_PAGE_SIZE,
  setHealth,
  updateFilterTabUI,
  updateWindowTabUI,
} from "./ui.js";

const els = {
  healthPill: document.getElementById("health-pill"),
  sourcesButton: document.getElementById("sources-button"),
  statusDrawer: document.getElementById("system-status-panel"),
  refreshStatusBtn: document.getElementById("refresh-status-btn"),
  sysDb: document.getElementById("sys-db"),
  sysSolr: document.getElementById("sys-solr"),
  sysSearchMode: document.getElementById("sys-search-mode"),
  sysTechCoverage: document.getElementById("sys-tech-coverage"),
  sysComputedAt: document.getElementById("sys-computed-at"),
  sysSources: document.getElementById("sys-sources"),
  provenanceBanner: document.getElementById("provenance-banner"),
  provenanceMessage: document.getElementById("provenance-message"),
  retryBannerBtn: document.getElementById("retry-live-btn"),
  introVideo: document.getElementById("intro-video"),
  introPlayToggle: document.getElementById("intro-play-toggle"),
  introSearchCta: document.getElementById("intro-search-cta"),
  searchForm: document.getElementById("search-form"),
  query: document.getElementById("query"),
  locationInput: document.getElementById("location-input"),
  detectLocationBtn: document.getElementById("detect-location-btn"),
  includeRemote: document.getElementById("include-remote"),
  nearMeChip: document.getElementById("near-me-chip"),
  locationStatus: document.getElementById("location-status"),
  searchError: document.getElementById("search-error"),
  searchButton: document.getElementById("search-button"),
  clearSearch: document.getElementById("clear-search"),
  trendGrid: document.getElementById("trend-grid"),
  trendNote: document.getElementById("trend-note"),
  trendSort: document.getElementById("trend-sort"),
  skillFilter: document.getElementById("skill-filter"),
  filterTabs: Array.from(document.querySelectorAll("[data-direction]")),
  windowTabs: Array.from(document.querySelectorAll("[data-window]")),
  compareHeading: document.getElementById("compare-heading"),
  compareForm: document.getElementById("compare-form"),
  compareSelectA: document.getElementById("compare-skill-a"),
  compareSelectB: document.getElementById("compare-skill-b"),
  compareError: document.getElementById("compare-error"),
  compareOutput: document.getElementById("compare-output"),
  compareEmpty: document.getElementById("compare-empty"),
  searchSection: document.getElementById("search-section"),
  compareLegend: document.getElementById("compare-legend"),
  compareChart: document.getElementById("compare-chart"),
  compareHeadA: document.getElementById("compare-head-a"),
  compareHeadB: document.getElementById("compare-head-b"),
  compareTableBody: document.getElementById("compare-table-body"),
  resultsGrid: document.getElementById("results-grid"),
  searchState: document.getElementById("search-state"),
  resultCount: document.getElementById("result-count"),
  searchPagination: document.getElementById("search-pagination"),
  prevPage: document.getElementById("prev-page"),
  nextPage: document.getElementById("next-page"),
  pageInfo: document.getElementById("page-info"),
  totalRecords: document.getElementById("total-records"),
  techRecordsHelp: document.getElementById("tech-records-help"),
  distinctJobs: document.getElementById("distinct-jobs"),
  sourcesHelp: document.getElementById("sources-help"),
  trackedSkills: document.getElementById("tracked-skills"),
  stableSkillsHelp: document.getElementById("stable-skills-help"),
  risingSkills: document.getElementById("rising-skills"),
  decliningSkills: document.getElementById("declining-skills"),
  freshnessValue: document.getElementById("freshness-value"),
  freshnessLabel: document.getElementById("freshness-label"),
  plainLanguageCopy: document.getElementById("plain-language-copy"),
  skillDialog: document.getElementById("skill-dialog"),
  skillDialogTitle: document.getElementById("skill-dialog-title"),
  skillDetailMeta: document.getElementById("skill-detail-meta"),
  skillDetailMetrics: document.getElementById("skill-detail-metrics"),
  skillChart: document.getElementById("skill-chart"),
  skillTableBody: document.getElementById("skill-table-body"),
  closeSkillDialog: document.getElementById("close-skill-dialog"),
  skillDialogDone: document.getElementById("skill-dialog-done"),
  skillSearchCta: document.getElementById("skill-search-cta"),
};

const state = createInitialState();

function toggleStatusDrawer() {
  const willOpen = els.statusDrawer.hidden;
  els.statusDrawer.hidden = !willOpen;
  els.healthPill.setAttribute("aria-expanded", String(willOpen));
  if (els.sourcesButton) {
    els.sourcesButton.setAttribute("aria-expanded", String(willOpen));
  }
}

function updateLocationStatusText(text) {
  if (!els.locationStatus) return;
  if (!text) {
    els.locationStatus.hidden = true;
    els.locationStatus.textContent = "";
    return;
  }
  els.locationStatus.hidden = false;
  els.locationStatus.textContent = text;
}

function updateNearMeChip() {
  if (!els.nearMeChip) return;
  if (state.detectedLocation) {
    els.nearMeChip.hidden = false;
    els.nearMeChip.dataset.location = state.detectedLocation;
    els.nearMeChip.textContent = `Near me (${state.detectedLocation})`;
  } else {
    els.nearMeChip.hidden = true;
  }
}

async function fetchSkillDetail(skillName, windowDays = null) {
  const normalized = String(skillName || "").trim().toLowerCase();
  if (!normalized) return null;
  const qs = windowDays ? `?window_days=${encodeURIComponent(windowDays)}` : "";
  try {
    return await requestJson(state.apiBase, `/skills/${encodeURIComponent(normalized)}${qs}`);
  } catch {
    return DEMO_DATA.trends.find((item) => item.skill.toLowerCase() === normalized) || null;
  }
}

async function loadDashboard() {
  renderLoadingSkeletons(els);
  try {
    const [health, trends, stats] = await Promise.all([
      requestJson(state.apiBase, "/health"),
      requestJson(state.apiBase, "/skills/trending?direction=all&limit=100"),
      requestJson(state.apiBase, "/stats"),
    ]);
    state.latestHealth = health;
    state.latestStats = stats;
    state.allTrends = trends;
    state.sourceLabel = "Live data";

    if (health.status === "ok") {
      setHealth(els, "Live data connected", "positive");
    } else if (health.status === "degraded") {
      setHealth(els, "Live data (DB search fallback)", "warning");
    } else {
      setHealth(els, "Service degraded", "error");
    }

    renderSystemStatus(els, health, stats);
    renderStats(els, state, trends, stats, state.sourceLabel);
    renderTrends(els, state);
    populateCompareSelectors(els, state);
  } catch (error) {
    state.latestHealth = null;
    state.latestStats = null;
    state.allTrends = DEMO_DATA.trends;
    state.sourceLabel = "Demo";
    setHealth(els, "Demo mode", "warning");
    renderSystemStatus(els, null, null);
    renderStats(els, state, DEMO_DATA.trends, null, "Demo");
    renderTrends(els, state);
    populateCompareSelectors(els, state);
    els.plainLanguageCopy.textContent =
      "Demo mode keeps the dashboard usable while the API is offline. Retry live data above once the service responds. Demo figures are samples, not market data.";
    console.warn(error);
  }
}

async function openSkillDetail(skillName, windowDays = state.activeWindowDays || 30) {
  const normalized = String(skillName || "").trim().toLowerCase();
  if (!normalized) return;

  state.activeSkill = normalized;
  state.activeWindowDays = Number(windowDays) || 30;
  updateWindowTabUI(els, state.activeWindowDays);
  syncUrl(state);
  updateDocumentMeta(state);

  els.skillDialogTitle.textContent = normalized;
  els.skillDetailMeta.textContent = "Loading trend history...";
  els.skillDetailMetrics.innerHTML = "";
  els.skillChart.innerHTML = `<p class="result-meta">Loading chart...</p>`;
  els.skillTableBody.innerHTML = "";

  if (typeof els.skillDialog.showModal === "function" && !els.skillDialog.open) {
    els.skillDialog.showModal();
  }

  const detail = await fetchSkillDetail(normalized, state.activeWindowDays);
  if (!detail) {
    els.skillDetailMeta.textContent = `Could not load detail for "${normalized}".`;
    els.skillChart.innerHTML = `<p class="result-meta">Skill history is unavailable right now.</p>`;
    return;
  }
  renderSkillDetail(els, detail);
}

function closeSkillModal() {
  if (els.skillDialog.open) {
    els.skillDialog.close();
  }
  state.activeSkill = null;
  syncUrl(state);
  updateDocumentMeta(state);
}

async function runComparison(skillA, skillB) {
  const a = String(skillA || "").trim().toLowerCase();
  const b = String(skillB || "").trim().toLowerCase();
  if (!a || !b || a === b) {
    els.compareError.hidden = false;
    els.compareError.textContent = "Choose two different skills to compare.";
    return;
  }
  els.compareError.hidden = true;
  state.compareA = a;
  state.compareB = b;
  els.compareSelectA.value = a;
  els.compareSelectB.value = b;
  syncUrl(state);
  updateDocumentMeta(state);

  const [detailA, detailB] = await Promise.all([fetchSkillDetail(a), fetchSkillDetail(b)]);
  if (!detailA || !detailB) {
    els.compareError.hidden = false;
    els.compareError.textContent = "Could not load historical series for both skills.";
    return;
  }
  renderComparison(els, detailA, detailB);
}

function revealResults() {
  if (!els.searchSection) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  els.searchSection.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
}

async function performSearch(query, offset = 0, { scroll = false } = {}) {
  const trimmed = String(query || "").trim();
  const locationVal = (els.locationInput ? els.locationInput.value : state.searchLocation || "").trim();
  const includeRemote = els.includeRemote ? Boolean(els.includeRemote.checked) : state.includeRemote;

  if (trimmed.length < 2 && !locationVal) {
    if (els.searchError) {
      els.searchError.hidden = false;
      els.searchError.textContent = "Enter at least 2 characters for a keyword, or pick a location.";
    }
    return;
  }
  if (els.searchError) {
    els.searchError.hidden = true;
    els.searchError.textContent = "";
  }

  state.searchQuery = trimmed;
  state.searchLocation = locationVal;
  state.includeRemote = includeRemote;
  state.searchOffset = Math.max(0, offset);
  syncUrl(state);

  els.searchButton.disabled = true;
  els.searchButton.textContent = "Searching...";
  renderSearchSkeletons(els);
  if (scroll) revealResults();

  const params = new URLSearchParams();
  if (trimmed) params.set("q", trimmed);
  if (locationVal) params.set("location", locationVal);
  params.set("include_remote", String(includeRemote));
  params.set("limit", String(SEARCH_PAGE_SIZE));
  params.set("offset", String(state.searchOffset));

  try {
    const data = await requestJson(state.apiBase, `/search?${params.toString()}`);
    state.searchTotal = Number(data.total || 0);
    const engineLabel = data.engine === "database_fallback" ? "Database fallback" : "Solr search";
    renderSearchResults(
      els,
      data.items || [],
      trimmed,
      state.searchTotal,
      state.searchOffset,
      engineLabel,
      locationVal,
      includeRemote
    );
  } catch (error) {
    const fallback = DEMO_DATA.jobs.filter((job) => {
      const haystack = `${job.title} ${job.company} ${(job.tags || []).join(" ")} ${job.description}`.toLowerCase();
      const matchesQuery = !trimmed || haystack.includes(trimmed.toLowerCase());
      const jobLoc = String(job.location || "").toLowerCase();
      const matchesLoc =
        !locationVal ||
        jobLoc.includes(locationVal.toLowerCase()) ||
        (includeRemote && job.is_remote && jobLoc.includes("worldwide"));
      return matchesQuery && matchesLoc;
    });
    if (fallback.length) {
      state.searchTotal = fallback.length;
      renderSearchResults(
        els,
        fallback,
        trimmed,
        fallback.length,
        0,
        "Demo results",
        locationVal,
        includeRemote
      );
    } else {
      els.resultsGrid.removeAttribute("aria-busy");
      els.resultsGrid.hidden = true;
      els.searchPagination.hidden = true;
      els.searchState.hidden = false;
      els.searchState.textContent = `Could not load live results: ${error.message}`;
      els.resultCount.textContent = "Live search is unavailable";
    }
    setHealth(els, "Offline, showing demo", "warning");
  } finally {
    els.searchButton.disabled = false;
    els.searchButton.textContent = "Search";
  }
}

function clearSearchResults() {
  state.searchQuery = "";
  state.searchLocation = "";
  state.searchOffset = 0;
  state.searchTotal = 0;
  els.query.value = "";
  if (els.locationInput) els.locationInput.value = "";
  if (els.searchError) els.searchError.hidden = true;
  updateLocationStatusText("");
  els.clearSearch.hidden = true;
  els.resultsGrid.hidden = true;
  els.resultsGrid.innerHTML = "";
  els.searchPagination.hidden = true;
  els.searchState.hidden = false;
  els.searchState.textContent = "Use the search box above to list recent postings.";
  els.resultCount.textContent = "Search for a skill, role, or location to see matching jobs.";
  syncUrl(state);
}

async function handleDetectLocation() {
  if (!els.detectLocationBtn) return;
  els.detectLocationBtn.disabled = true;
  els.detectLocationBtn.textContent = "Locating...";
  try {
    const detected = await detectBrowserLocation();
    if (detected.location) {
      state.detectedLocation = detected.location;
      state.searchLocation = detected.location;
      if (els.locationInput) els.locationInput.value = detected.location;
      updateNearMeChip();
      updateLocationStatusText(
        detected.source === "geolocation"
          ? `Detected via browser location: ${detected.location}`
          : `Detected via timezone: ${detected.location}`
      );
      await performSearch(els.query.value, 0, { scroll: true });
    } else {
      updateLocationStatusText("Could not determine region automatically. Enter a city or country.");
    }
  } finally {
    els.detectLocationBtn.disabled = false;
    els.detectLocationBtn.textContent = "Use my location";
  }
}

document.addEventListener("click", (event) => {
  const queryBtn = event.target.closest("[data-query]");
  if (queryBtn) {
    els.query.value = queryBtn.dataset.query || "";
    performSearch(els.query.value, 0, { scroll: true });
    return;
  }

  const locBtn = event.target.closest("[data-location]");
  if (locBtn) {
    const chosen = locBtn.dataset.location || "";
    if (els.locationInput) els.locationInput.value = chosen;
    state.searchLocation = chosen;
    updateLocationStatusText(chosen ? `Filtering jobs near ${chosen}` : "Showing all locations");
    if (chosen || els.query.value.trim().length >= 2) {
      performSearch(els.query.value, 0, { scroll: true });
    }
    return;
  }

  const skillBtn = event.target.closest("[data-skill]");
  if (skillBtn) {
    const skill = skillBtn.dataset.skill || "";
    if (skill) openSkillDetail(skill, state.activeWindowDays);
    return;
  }

  const comparePickBtn = event.target.closest("[data-compare-pick]");
  if (comparePickBtn) {
    const picked = (comparePickBtn.dataset.comparePick || "").toLowerCase();
    const other =
      state.allTrends.find((t) => t.skill.toLowerCase() !== picked)?.skill ||
      els.compareSelectB.value;
    if (picked && other && picked !== other) {
      runComparison(picked, other);
      els.compareHeading.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    return;
  }

  const windowBtn = event.target.closest("[data-window]");
  if (windowBtn && state.activeSkill) {
    const days = Number(windowBtn.dataset.window) || 30;
    openSkillDetail(state.activeSkill, days);
    return;
  }

  const presetBtn = event.target.closest("[data-compare]");
  if (presetBtn) {
    const [a, b] = (presetBtn.dataset.compare || "").split(",");
    if (a && b) runComparison(a, b);
    return;
  }

  const filterTab = event.target.closest("[data-direction]");
  if (filterTab) {
    state.direction = filterTab.dataset.direction || "all";
    updateFilterTabUI(els, state);
    renderTrends(els, state);
    syncUrl(state);
  }
});

els.healthPill.addEventListener("click", toggleStatusDrawer);
if (els.sourcesButton) {
  els.sourcesButton.addEventListener("click", toggleStatusDrawer);
}

els.refreshStatusBtn.addEventListener("click", () => {
  loadDashboard();
});

els.retryBannerBtn.addEventListener("click", () => {
  loadDashboard();
});

if (els.introSearchCta) {
  els.introSearchCta.addEventListener("click", () => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (els.searchForm) {
      els.searchForm.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
    }
    if (els.query) els.query.focus({ preventScroll: true });
  });
}

if (els.introVideo && els.introPlayToggle) {
  const syncVideoButton = () => {
    const paused = els.introVideo.paused;
    els.introPlayToggle.textContent = paused ? "Play video" : "Pause video";
    els.introPlayToggle.setAttribute("aria-pressed", String(paused));
  };

  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    els.introVideo.pause();
  }
  syncVideoButton();

  els.introPlayToggle.addEventListener("click", () => {
    if (els.introVideo.paused) {
      els.introVideo.play().catch(() => {});
    } else {
      els.introVideo.pause();
    }
    syncVideoButton();
  });
  els.introVideo.addEventListener("play", syncVideoButton);
  els.introVideo.addEventListener("pause", syncVideoButton);
}

els.trendSort.addEventListener("change", () => {
  state.sort = els.trendSort.value;
  renderTrends(els, state);
  syncUrl(state);
});

els.skillFilter.addEventListener("input", () => {
  state.skillFilter = els.skillFilter.value;
  renderTrends(els, state);
});

els.compareForm.addEventListener("submit", (event) => {
  event.preventDefault();
  runComparison(els.compareSelectA.value, els.compareSelectB.value);
});

if (els.detectLocationBtn) {
  els.detectLocationBtn.addEventListener("click", handleDetectLocation);
}

if (els.includeRemote) {
  els.includeRemote.addEventListener("change", () => {
    state.includeRemote = Boolean(els.includeRemote.checked);
    if (state.searchQuery || state.searchLocation) {
      performSearch(els.query.value, 0, { scroll: false });
    }
  });
}

els.closeSkillDialog.addEventListener("click", closeSkillModal);
els.skillDialogDone.addEventListener("click", closeSkillModal);
els.skillSearchCta.addEventListener("click", () => {
  const skill = state.activeSkill;
  closeSkillModal();
  if (skill) {
    els.query.value = skill;
    performSearch(skill, 0, { scroll: true });
  }
});

els.searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  performSearch(els.query.value, 0, { scroll: true });
});
els.clearSearch.addEventListener("click", clearSearchResults);

els.prevPage.addEventListener("click", () => {
  if (state.searchOffset >= SEARCH_PAGE_SIZE) {
    performSearch(state.searchQuery, state.searchOffset - SEARCH_PAGE_SIZE, { scroll: true });
  }
});

els.nextPage.addEventListener("click", () => {
  if (state.searchOffset + SEARCH_PAGE_SIZE < state.searchTotal) {
    performSearch(state.searchQuery, state.searchOffset + SEARCH_PAGE_SIZE, { scroll: true });
  }
});

if (els.skillDialog && typeof els.skillDialog.addEventListener === "function") {
  els.skillDialog.addEventListener("click", (event) => {
    if (event.target === els.skillDialog) {
      closeSkillModal();
    }
  });
  els.skillDialog.addEventListener("cancel", () => {
    state.activeSkill = null;
    syncUrl(state);
    updateDocumentMeta(state);
  });
}

async function bootstrap() {
  readUrlParams(state);

  const tzDetected = detectTimezoneLocation();
  state.detectedLocation = tzDetected.location;
  if (!state.hasExplicitLocation && tzDetected.location) {
    state.searchLocation = tzDetected.location;
    updateLocationStatusText(`Auto-detected region: ${tzDetected.location} (local matches shown first)`);
  }
  if (els.locationInput) els.locationInput.value = state.searchLocation;
  if (els.includeRemote) els.includeRemote.checked = state.includeRemote;
  updateNearMeChip();

  updateFilterTabUI(els, state);
  updateDocumentMeta(state);

  await loadDashboard();

  if (state.searchQuery) {
    els.query.value = state.searchQuery;
    performSearch(state.searchQuery, 0, { scroll: false });
  } else if (state.searchLocation) {
    // Automatically show jobs filtered for the user's current location right away!
    performSearch("", 0, { scroll: false });
  }
  if (state.compareA && state.compareB) {
    runComparison(state.compareA, state.compareB);
  }
  if (state.activeSkill) {
    openSkillDetail(state.activeSkill, state.activeWindowDays);
  }
}

bootstrap();
