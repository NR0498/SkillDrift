import { buildComparisonSvg, buildTrendSvg } from "./charts.js";
import {
  capitalize,
  esc,
  formatCount,
  formatDrift,
  formatPct,
  formatSlope,
  safeHttpUrl,
  shortText, isAcronym, plural,
  statusTone,
} from "./sanitize.js";

export const SEARCH_PAGE_SIZE = 20;

export function setHealth(els, text, tone = "neutral") {
  els.healthPill.textContent = text;
  els.healthPill.dataset.tone = tone;
}

export function setProvenanceBanner(els, message, showRetry = false) {
  if (!message) {
    els.provenanceBanner.hidden = true;
    els.provenanceMessage.textContent = "";
    els.retryBannerBtn.hidden = true;
    return;
  }
  els.provenanceBanner.hidden = false;
  els.provenanceMessage.textContent = message;
  els.retryBannerBtn.hidden = !showRetry;
}

export function renderSystemStatus(els, health, stats) {
  els.sysDb.textContent = health?.database || "unavailable";
  els.sysSolr.textContent = health?.solr || "unavailable";
  const mode = health?.search_mode || "unavailable";
  els.sysSearchMode.textContent =
    mode === "database_fallback" ? "Database fallback (FTS)" : mode;

  if (stats) {
    const total = Number(stats.total_records || 0);
    const tech = Number(stats.tech_records ?? total);
    const pct = total > 0 ? Math.round((tech / total) * 100) : 0;
    els.sysTechCoverage.textContent = `${tech.toLocaleString()} / ${total.toLocaleString()} (${pct}%)`;
    els.sysComputedAt.textContent = stats.computed_at
      ? String(stats.computed_at).replace("T", " ").slice(0, 19) + " UTC"
      : "Not computed yet";
    const sources = Array.isArray(stats.sources) && stats.sources.length ? stats.sources : ["none"];
    els.sysSources.innerHTML = sources
      .map((src) => `<span class="source-badge">${esc(src)}</span>`)
      .join("");
    if (els.sourcesButton) {
      const count = Array.isArray(stats.sources) ? stats.sources.length : 0;
      els.sourcesButton.textContent =
        count > 0 ? `Data sources (${count})` : "Data sources";
    }
  } else {
    els.sysTechCoverage.textContent = "Demo mode";
    els.sysComputedAt.textContent = "Demo mode";
    els.sysSources.innerHTML = `<span class="source-badge">demo</span>`;
    if (els.sourcesButton) {
      els.sourcesButton.textContent = "Data sources";
    }
  }
}

export function renderLoadingSkeletons(els) {
  els.trendGrid.setAttribute("aria-busy", "true");
  els.trendNote.textContent = "Loading the latest trend run...";
  els.trendGrid.innerHTML = Array.from({ length: 6 })
    .map(
      () => `
      <div class="trend-card skeleton-card" aria-hidden="true">
        <div class="trend-id">
          <div class="skeleton-line skeleton-title"></div>
          <div class="skeleton-line skeleton-sub"></div>
        </div>
        <div class="skeleton-line"></div>
        <div class="skeleton-line"></div>
        <div class="skeleton-line"></div>
        <div class="skeleton-line skeleton-foot"></div>
      </div>
    `
    )
    .join("");
}

export function renderSearchSkeletons(els) {
  els.searchState.hidden = true;
  els.searchPagination.hidden = true;
  els.resultsGrid.hidden = false;
  els.resultsGrid.setAttribute("aria-busy", "true");
  els.resultsGrid.innerHTML = Array.from({ length: 3 })
    .map(
      () => `
      <article class="result-card skeleton-card" aria-hidden="true">
        <div>
          <div class="skeleton-line skeleton-title"></div>
          <div class="skeleton-line skeleton-sub"></div>
          <div class="skeleton-line skeleton-foot"></div>
        </div>
      </article>
    `
    )
    .join("");
}

export function renderStats(els, state, trends, stats, sourceLabel) {
  const rising =
    stats?.rising_skills ?? trends.filter((item) => item.status === "rising").length;
  const declining =
    stats?.declining_skills ?? trends.filter((item) => item.status === "declining").length;
  const stable =
    stats?.stable_skills ?? trends.filter((item) => item.status === "stable").length;
  const tracked = stats?.tracked_skills ?? trends.length;

  els.totalRecords.textContent = formatCount(stats?.total_records);
  els.distinctJobs.textContent = formatCount(stats?.distinct_jobs);
  els.trackedSkills.textContent = formatCount(tracked);
  els.risingSkills.textContent = formatCount(rising);
  els.decliningSkills.textContent = formatCount(declining);
  els.freshnessValue.textContent =
    stats?.snapshot_count !== undefined && stats?.snapshot_count !== null
      ? `${stats.snapshot_count} ${plural(stats.snapshot_count, "day")}`
      : sourceLabel;

  if (stats) {
    els.techRecordsHelp.textContent = `${formatCount(stats.tech_records)} verified tech rows across all dates.`;
    const srcText =
      Array.isArray(stats.sources) && stats.sources.length
        ? stats.sources.map(capitalize).join(", ")
        : "local store";
    els.sourcesHelp.textContent = `Sources: ${srcText}.`;
    els.stableSkillsHelp.textContent = `${formatCount(stable)} ${plural(stable, "skill")} stable within ±0.30 pp.`;
  }

  els.freshnessLabel.textContent = state.latestHealth
    ? `${stats?.real_records ?? 0} real and ${stats?.simulated_records ?? 0} simulated rows. Latest: ${stats?.latest_snapshot || "unknown"}.`
    : sourceLabel === "Demo"
      ? "Demo data is visible because the API was not reachable."
      : "Waiting for the latest run.";

  if (sourceLabel === "Demo") {
    setProvenanceBanner(
      els,
      "Demo mode active: The SkillDrift API was unreachable, so sample trend data is shown. Do not treat demo figures as live market conclusions.",
      true
    );
  } else if (stats?.simulated_records > 0) {
    setProvenanceBanner(
      els,
      `Notice: This dataset contains ${stats.simulated_records.toLocaleString()} simulated historical rows alongside ${(stats.real_records ?? 0).toLocaleString()} real job rows. Simulated backfill is for demonstration only.`,
      false
    );
  } else {
    setProvenanceBanner(els, "", false);
  }
}

export function getFilteredTrends(state) {
  let filtered =
    state.direction === "all"
      ? [...state.allTrends]
      : state.allTrends.filter((item) => item.status === state.direction);

  const needle = (state.skillFilter || "").trim().toLowerCase();
  if (needle) {
    filtered = filtered.filter((item) => item.skill.toLowerCase().includes(needle));
  }

  if (state.sort === "demand") {
    filtered.sort((a, b) => Number(b.current_pct) - Number(a.current_pct));
  } else if (state.sort === "slope") {
    filtered.sort((a, b) => Math.abs(Number(b.slope_per_day || 0)) - Math.abs(Number(a.slope_per_day || 0)));
  } else if (state.sort === "alpha") {
    filtered.sort((a, b) => a.skill.localeCompare(b.skill));
  } else if (state.direction === "declining") {
    filtered.sort((a, b) => Number(a.drift) - Number(b.drift));
  } else if (state.direction === "rising") {
    filtered.sort((a, b) => Number(b.drift) - Number(a.drift));
  } else {
    filtered.sort((a, b) => Math.abs(Number(b.drift)) - Math.abs(Number(a.drift)));
  }
  return filtered;
}

export function updateFilterTabUI(els, state) {
  const counts = {
    all: state.allTrends.length,
    rising: state.allTrends.filter((t) => t.status === "rising").length,
    declining: state.allTrends.filter((t) => t.status === "declining").length,
    stable: state.allTrends.filter((t) => t.status === "stable").length,
  };
  const labels = { all: "All", rising: "Rising", declining: "Declining", stable: "Stable" };

  els.filterTabs.forEach((tab) => {
    const dir = tab.dataset.direction || "all";
    const active = dir === state.direction;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", String(active));
    tab.textContent = counts.all > 0 ? `${labels[dir]} (${counts[dir]})` : labels[dir];
  });
  if (els.trendSort) {
    els.trendSort.value = state.sort;
  }
}

export function updateWindowTabUI(els, windowDays) {
  els.windowTabs.forEach((btn) => {
    const active = Number(btn.dataset.window) === Number(windowDays);
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

export function populateCompareSelectors(els, state) {
  const names = state.allTrends.map((t) => t.skill).sort((a, b) => a.localeCompare(b));
  if (names.length < 2) return;

  const optionsHtml = names
    .map((name) => `<option value="${esc(name)}">${esc(capitalize(name))}</option>`)
    .join("");
  els.compareSelectA.innerHTML = optionsHtml;
  els.compareSelectB.innerHTML = optionsHtml;

  const defaultA = state.compareA && names.includes(state.compareA) ? state.compareA : names[0];
  const fallbackB = names.find((n) => n !== defaultA) || names[1];
  const defaultB =
    state.compareB && names.includes(state.compareB) && state.compareB !== defaultA
      ? state.compareB
      : fallbackB;

  els.compareSelectA.value = defaultA;
  els.compareSelectB.value = defaultB;
}

export function renderTrends(els, state) {
  els.trendGrid.removeAttribute("aria-busy");
  updateFilterTabUI(els, state);
  const trends = getFilteredTrends(state);
  if (!trends.length) {
    const emptyMsg =
      state.allTrends.length === 0
        ? "No trend data is available yet. Run the pipeline to compute trends."
        : state.skillFilter
          ? `No skills matched “${state.skillFilter}”.`
          : `No ${state.direction} skills match this filter right now.`;
    els.trendGrid.innerHTML = `<div class="empty-state">${esc(emptyMsg)}</div>`;
    els.trendNote.textContent = `0 of ${state.allTrends.length} skills shown`;
    return;
  }

  // One shared scale for every change bar, so rows can be compared at a glance.
  const maxAbsDrift = Math.max(
    0.01,
    ...state.allTrends.map((t) => Math.abs(Number(t.drift) || 0))
  );

  els.trendGrid.innerHTML = trends
    .map((item) => {
      const tone = statusTone(item.status);
      const drift = Number(item.drift) || 0;
      const barWidth = ((Math.abs(drift) / maxAbsDrift) * 50).toFixed(1);
      const barDir = drift >= 0 ? "is-up" : "is-down";
      const lowSample = item.low_sample_warning ? " · low sample" : "";
      return `
        <article class="trend-card" style="--tone:${tone}">
          <div class="trend-id">
            <h3 class="skill-name${isAcronym(item.skill) ? " is-acronym" : ""}">${esc(item.skill)}</h3>
            <p class="trend-status">
              <span class="tone">${esc(capitalize(item.status))}</span>
              · ${esc(item.snapshots)}&nbsp;snapshots · ${formatCount(item.sample_size)}&nbsp;jobs${esc(lowSample)}
            </p>
          </div>
          <div class="trend-share">
            <span class="metric-label">Share now</span>
            <span class="metric-value">${formatPct(item.current_pct)}</span>
          </div>
          <div class="trend-change">
            <span class="metric-label">Change</span>
            <span class="metric-value tone">${formatDrift(item.drift)}</span>
            <span class="drift-bar" aria-hidden="true"><span class="drift-fill ${barDir}" style="--w:${barWidth}%"></span></span>
          </div>
          <div class="trend-slope">
            <span class="metric-label">Daily slope</span>
            <span class="metric-value">${formatSlope(item.slope_per_day)}</span>
          </div>
          <div class="trend-actions">
            <button type="button" class="link-button is-primary" data-skill="${esc(item.skill)}">Open chart<span class="sr-only"> for ${esc(item.skill)}</span></button>
            <button type="button" class="link-button" data-compare-pick="${esc(item.skill)}">Compare<span class="sr-only"> ${esc(item.skill)}</span></button>
          </div>
        </article>
      `;
    })
    .join("");

  els.trendNote.textContent = `Showing ${trends.length} of ${state.allTrends.length} tracked skills (${state.sourceLabel.toLowerCase()})`;
}

export function renderSkillDetail(els, detail) {
  const tone = statusTone(detail.status);
  const provenanceParts = [
    `Status: ${detail.status}`,
    detail.window_days ? `Window: ${detail.window_days}d` : null,
    detail.contains_simulated ? "Includes simulated snapshots" : "Real snapshots",
    detail.low_sample_warning ? "Low sample warning" : null,
  ].filter(Boolean);

  els.skillDialogTitle.textContent = detail.skill; els.skillDialogTitle.classList.toggle("is-acronym", isAcronym(detail.skill));
  els.skillDetailMeta.textContent = provenanceParts.join(" · ");
  els.skillDetailMetrics.innerHTML = `
    <div class="trend-metric">
      <div class="metric-label">Share now</div>
      <div class="metric-value">${formatPct(detail.current_pct)}</div>
    </div>
    <div class="trend-metric">
      <div class="metric-label">Change in window</div>
      <div class="metric-value">${formatDrift(detail.drift)}</div>
    </div>
    <div class="trend-metric">
      <div class="metric-label">Daily slope</div>
      <div class="metric-value">${formatSlope(detail.slope_per_day)}</div>
    </div>
    <div class="trend-metric">
      <div class="metric-label">Jobs in latest sample</div>
      <div class="metric-value">${formatCount(detail.sample_size)}</div>
    </div>
  `;

  const points = Array.isArray(detail.trend) ? detail.trend : [];
  els.skillChart.innerHTML = buildTrendSvg(detail.skill, points, tone);
  els.skillTableBody.innerHTML = points
    .map(
      (pt) => `
      <tr>
        <td>${esc(pt.date)}</td>
        <td>${formatPct(pt.pct)}</td>
        <td>${pt.mentions !== undefined && pt.mentions !== null ? formatCount(pt.mentions) : "--"}</td>
        <td>${pt.total_jobs !== undefined && pt.total_jobs !== null ? formatCount(pt.total_jobs) : "--"}</td>
      </tr>
    `
    )
    .join("");
}

export function renderComparison(els, detailA, detailB) {
  els.compareOutput.hidden = false;
  if (els.compareEmpty) els.compareEmpty.hidden = true;
  els.compareLegend.innerHTML = `
    <span class="legend-item">
      <span class="legend-swatch swatch-a" aria-hidden="true"></span>
      <strong>${esc(capitalize(detailA.skill))}</strong>
      <span>${formatPct(detailA.current_pct)} (${formatDrift(detailA.drift)})</span>
    </span>
    <span class="legend-item">
      <span class="legend-swatch swatch-b" aria-hidden="true"></span>
      <strong>${esc(capitalize(detailB.skill))}</strong>
      <span>${formatPct(detailB.current_pct)} (${formatDrift(detailB.drift)})</span>
    </span>
  `;
  els.compareChart.innerHTML = buildComparisonSvg(detailA, detailB);

  const mapA = new Map((detailA.trend || []).map((p) => [p.date, p.pct]));
  const mapB = new Map((detailB.trend || []).map((p) => [p.date, p.pct]));
  const dates = Array.from(new Set([...mapA.keys(), ...mapB.keys()])).sort();
  els.compareHeadA.textContent = capitalize(detailA.skill);
  els.compareHeadB.textContent = capitalize(detailB.skill);
  els.compareTableBody.innerHTML = dates
    .map(
      (d) => `
      <tr>
        <td>${esc(d)}</td>
        <td>${mapA.has(d) ? formatPct(mapA.get(d)) : "--"}</td>
        <td>${mapB.has(d) ? formatPct(mapB.get(d)) : "--"}</td>
      </tr>
    `
    )
    .join("");
}

export function renderSearchResults(
  els,
  items,
  query,
  total,
  offset,
  engineLabel,
  location = "",
  includeRemote = true
) {
  els.resultsGrid.removeAttribute("aria-busy");
  els.clearSearch.hidden = false;
  const scopeParts = [];
  if (query) scopeParts.push(`“${query}”`);
  if (location) {
    scopeParts.push(
      includeRemote && !["worldwide", "anywhere", "global", "remote"].includes(location.toLowerCase())
        ? `near ${location} (+ worldwide remote)`
        : `in ${location}`
    );
  }
  const scopeText = scopeParts.join(" ") || "your filters";

  if (!items.length) {
    els.resultsGrid.hidden = true;
    els.searchPagination.hidden = true;
    els.searchState.hidden = false;
    els.searchState.textContent = location && !includeRemote
      ? `No local-only jobs matched ${scopeText}. Try enabling “Include worldwide remote” or broadening the location.`
      : `No jobs matched ${scopeText}. Try a broader term like “python”, “data”, or “cloud”.`;
    els.resultCount.textContent = `No matches for ${scopeText}.`;
    return;
  }

  els.searchState.hidden = true;
  els.resultsGrid.hidden = false;
  els.resultsGrid.innerHTML = items
    .map((job) => {
      const tags = Array.isArray(job.tags) ? job.tags.join(", ") : job.tags;
      const safeHref = safeHttpUrl(job.source_url);
      const sourceLink = safeHref
        ? `<a class="source-link" href="${esc(safeHref)}" target="_blank" rel="noopener noreferrer">Open source</a>`
        : "";
      const dateLabel =
        job.first_seen_date && job.last_seen_date && job.first_seen_date !== job.last_seen_date
          ? `${job.first_seen_date} → ${job.last_seen_date}`
          : job.last_seen_date || job.snapshot_date || "";
      const metaBadge = [job.source, dateLabel].filter(Boolean).join(" · ");
      const locLabel = (job.location || "").trim() || (job.is_remote ? "Worldwide" : "Location unspecified");
      const workMode = job.is_remote ? "Remote" : "On-site";
      const showWorkMode = locLabel.toLowerCase() !== workMode.toLowerCase();
      const locMarkup = showWorkMode
        ? `<span class="location-badge">${esc(locLabel)}</span> · <span class="mode-badge">${esc(workMode)}</span>`
        : `<span class="location-badge">${esc(locLabel)}</span>`;

      return `
        <article class="result-card">
          <div>
            <h3>${esc(job.title || "Untitled role")}</h3>
            <div class="result-meta">${esc(job.company || "Unknown company")} · ${locMarkup}</div>
            <div class="result-tags">${esc(tags || "No tags")}</div>
            <p class="result-snippet">${esc(shortText(job.description || "No description available."))}</p>
          </div>
          <div class="result-actions">
            ${sourceLink}
            <div class="result-meta">${esc(metaBadge || engineLabel)}</div>
          </div>
        </article>
      `;
    })
    .join("");

  const startNum = offset + 1;
  const endNum = offset + items.length;
  els.resultCount.textContent = `Showing ${startNum}–${endNum} of ${total.toLocaleString()} results for ${scopeText} (${engineLabel})`;

  if (total > SEARCH_PAGE_SIZE) {
    els.searchPagination.hidden = false;
    els.prevPage.disabled = offset <= 0;
    els.nextPage.disabled = offset + items.length >= total;
    els.pageInfo.textContent = `Page ${Math.floor(offset / SEARCH_PAGE_SIZE) + 1} of ${Math.ceil(total / SEARCH_PAGE_SIZE)}`;
  } else {
    els.searchPagination.hidden = true;
  }
}
