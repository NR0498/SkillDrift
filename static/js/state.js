import { resolveApiBase } from "./api.js";
import { capitalize } from "./sanitize.js";

export const DEFAULT_TITLE = "SkillDrift — Tech Skill Demand Tracker";
export const DEFAULT_DESCRIPTION =
  "See which technology skills are gaining or losing demand in live job postings.";

export function createInitialState() {
  return {
    apiBase: resolveApiBase(),
    allTrends: [],
    direction: "all",
    sort: "drift",
    skillFilter: "",
    sourceLabel: "Live data",
    latestHealth: null,
    latestStats: null,
    activeSkill: null,
    activeWindowDays: 30,
    compareA: "",
    compareB: "",
    searchQuery: "",
    searchLocation: "",
    detectedLocation: "",
    hasExplicitLocation: false,
    includeRemote: true,
    searchOffset: 0,
    searchTotal: 0,
  };
}

export function readUrlParams(state) {
  const params = new URLSearchParams(location.search);
  const dir = params.get("direction");
  if (["all", "rising", "declining", "stable"].includes(dir)) {
    state.direction = dir;
  }
  const sort = params.get("sort");
  if (["drift", "demand", "slope", "alpha"].includes(sort)) {
    state.sort = sort;
  }
  const q = params.get("q");
  if (q && q.trim().length >= 2) {
    state.searchQuery = q.trim();
  }
  if (params.has("location")) {
    state.searchLocation = (params.get("location") || "").trim();
    state.hasExplicitLocation = true;
  }
  if (params.has("include_remote")) {
    const raw = (params.get("include_remote") || "").toLowerCase();
    state.includeRemote = !["false", "0", "no"].includes(raw);
  }
  const skill = params.get("skill");
  if (skill && skill.trim()) {
    state.activeSkill = skill.trim().toLowerCase();
  }
  const compare = params.get("compare");
  if (compare) {
    const [a, b] = compare.split(",").map((s) => s.trim().toLowerCase());
    if (a && b && a !== b) {
      state.compareA = a;
      state.compareB = b;
    }
  }
}

export function syncUrl(state) {
  const params = new URLSearchParams();
  if (state.direction && state.direction !== "all") params.set("direction", state.direction);
  if (state.sort && state.sort !== "drift") params.set("sort", state.sort);
  if (state.searchQuery) params.set("q", state.searchQuery);
  if (state.searchLocation) params.set("location", state.searchLocation);
  if (state.includeRemote === false) params.set("include_remote", "false");
  if (state.activeSkill) params.set("skill", state.activeSkill);
  if (state.compareA && state.compareB && state.compareA !== state.compareB) {
    params.set("compare", `${state.compareA},${state.compareB}`);
  }
  const qs = params.toString();
  const nextUrl = qs ? `${location.pathname}?${qs}` : location.pathname;
  window.history.replaceState(null, "", nextUrl);
}

export function updateDocumentMeta(state) {
  const metaDesc = document.querySelector('meta[name="description"]');
  if (state.activeSkill) {
    const label = capitalize(state.activeSkill);
    document.title = `${label} Job Demand Trend — SkillDrift`;
    if (metaDesc) {
      metaDesc.setAttribute(
        "content",
        `Track ${label} job demand share, drift, and active technical job postings on SkillDrift.`
      );
    }
    return;
  }
  if (state.compareA && state.compareB) {
    const labelA = capitalize(state.compareA);
    const labelB = capitalize(state.compareB);
    document.title = `${labelA} vs ${labelB} Skill Demand — SkillDrift`;
    if (metaDesc) {
      metaDesc.setAttribute(
        "content",
        `Compare ${labelA} and ${labelB} hiring demand share across daily tech job snapshots on SkillDrift.`
      );
    }
    return;
  }
  document.title = DEFAULT_TITLE;
  if (metaDesc) {
    metaDesc.setAttribute("content", DEFAULT_DESCRIPTION);
  }
}
