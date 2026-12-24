import { esc, formatPct } from "./sanitize.js";

export function buildTrendSvg(skill, trendPoints, tone) {
  if (!trendPoints || !trendPoints.length) {
    return `<p class="result-meta">No historical trend points available for ${esc(skill)}.</p>`;
  }

  const width = 640;
  const height = 220;
  const padLeft = 50;
  const padRight = 20;
  const padTop = 20;
  const padBottom = 36;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const values = trendPoints.map((pt) => Number(pt.pct));
  const minVal = Math.min(...values);
  const maxVal = Math.max(...values);
  const span = Math.max(maxVal - minVal, 1);
  const yMin = Math.max(0, minVal - span * 0.15);
  const yMax = maxVal + span * 0.15;

  const coords = trendPoints.map((pt, idx) => {
    const x =
      trendPoints.length === 1
        ? padLeft + plotW / 2
        : padLeft + (idx / (trendPoints.length - 1)) * plotW;
    const y = padTop + plotH - ((Number(pt.pct) - yMin) / Math.max(yMax - yMin, 0.01)) * plotH;
    return { x, y, ...pt };
  });

  const linePath = coords
    .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
    .join(" ");
  const areaPath =
    coords.length > 1
      ? `${linePath} L${coords[coords.length - 1].x.toFixed(1)},${(padTop + plotH).toFixed(1)} L${coords[0].x.toFixed(1)},${(padTop + plotH).toFixed(1)} Z`
      : "";

  const gridTicks = [0, 0.5, 1].map((ratio) => {
    const val = yMin + (yMax - yMin) * ratio;
    const y = padTop + plotH - ratio * plotH;
    return `
      <line x1="${padLeft}" y1="${y.toFixed(1)}" x2="${width - padRight}" y2="${y.toFixed(1)}"
        stroke="#d9dcd6" />
      <text x="${padLeft - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#545a61" font-size="14">
        ${val.toFixed(1)}%
      </text>
    `;
  });

  const circles = coords
    .map(
      (c) => `
      <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4.5" fill="${tone}" stroke="#ffffff" stroke-width="2">
        <title>${esc(c.date)}: ${formatPct(c.pct)}</title>
      </circle>
    `
    )
    .join("");

  const firstDate = esc(coords[0].date);
  const lastDate = esc(coords[coords.length - 1].date);

  return `
    <svg class="trend-svg" viewBox="0 0 ${width} ${height}" role="img"
      aria-label="Demand share trend for ${esc(skill)} from ${firstDate} to ${lastDate}">
      <title>${esc(skill)} demand percentage trend</title>
      <desc>Line chart showing ${esc(skill)} demand percentage from ${formatPct(coords[0].pct)} on ${firstDate} to ${formatPct(coords[coords.length - 1].pct)} on ${lastDate}.</desc>
      ${gridTicks.join("")}
      ${areaPath ? `<path d="${areaPath}" fill="${tone}" fill-opacity="0.08" />` : ""}
      <path d="${linePath}" fill="none" stroke="${tone}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
      ${circles}
      <text x="${padLeft}" y="${height - 10}" fill="#545a61" font-size="14">${firstDate}</text>
      <text x="${width - padRight}" y="${height - 10}" text-anchor="end" fill="#545a61" font-size="14">${lastDate}</text>
    </svg>
  `;
}

export function buildComparisonSvg(detailA, detailB) {
  const pointsA = Array.isArray(detailA?.trend) ? detailA.trend : [];
  const pointsB = Array.isArray(detailB?.trend) ? detailB.trend : [];
  const allDates = Array.from(
    new Set([...pointsA.map((p) => p.date), ...pointsB.map((p) => p.date)])
  ).sort();

  if (!allDates.length) {
    return `<p class="result-meta">No overlapping snapshot dates available to compare.</p>`;
  }

  const mapA = new Map(pointsA.map((p) => [p.date, Number(p.pct)]));
  const mapB = new Map(pointsB.map((p) => [p.date, Number(p.pct)]));
  const allValues = [...mapA.values(), ...mapB.values()];
  const minVal = Math.min(...allValues);
  const maxVal = Math.max(...allValues);
  const span = Math.max(maxVal - minVal, 1);
  const yMin = Math.max(0, minVal - span * 0.15);
  const yMax = maxVal + span * 0.15;

  const width = 680;
  const height = 240;
  const padLeft = 52;
  const padRight = 22;
  const padTop = 22;
  const padBottom = 38;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const toX = (idx) =>
    allDates.length === 1 ? padLeft + plotW / 2 : padLeft + (idx / (allDates.length - 1)) * plotW;
  const toY = (val) => padTop + plotH - ((val - yMin) / Math.max(yMax - yMin, 0.01)) * plotH;

  const renderSeries = (valueMap, color, label) => {
    const coords = [];
    allDates.forEach((date, idx) => {
      if (valueMap.has(date)) {
        const pct = valueMap.get(date);
        coords.push({ x: toX(idx), y: toY(pct), date, pct });
      }
    });
    if (!coords.length) return "";
    const d = coords
      .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
      .join(" ");
    const dots = coords
      .map(
        (c) => `
        <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4" fill="${color}" stroke="#ffffff" stroke-width="2">
          <title>${esc(label)} · ${esc(c.date)}: ${formatPct(c.pct)}</title>
        </circle>
      `
      )
      .join("");
    return `<path d="${d}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />${dots}`;
  };

  const gridTicks = [0, 0.5, 1].map((ratio) => {
    const val = yMin + (yMax - yMin) * ratio;
    const y = padTop + plotH - ratio * plotH;
    return `
      <line x1="${padLeft}" y1="${y.toFixed(1)}" x2="${width - padRight}" y2="${y.toFixed(1)}"
        stroke="#d9dcd6" />
      <text x="${padLeft - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#545a61" font-size="14">
        ${val.toFixed(1)}%
      </text>
    `;
  });

  const firstDate = esc(allDates[0]);
  const lastDate = esc(allDates[allDates.length - 1]);

  return `
    <svg class="trend-svg" viewBox="0 0 ${width} ${height}" role="img"
      aria-label="Comparison chart for ${esc(detailA.skill)} versus ${esc(detailB.skill)} from ${firstDate} to ${lastDate}">
      <title>${esc(detailA.skill)} vs ${esc(detailB.skill)} demand trend comparison</title>
      <desc>Overlay line chart comparing ${esc(detailA.skill)} (latest ${formatPct(detailA.current_pct)}) and ${esc(detailB.skill)} (latest ${formatPct(detailB.current_pct)}).</desc>
      ${gridTicks.join("")}
      ${renderSeries(mapA, "#1f5f99", detailA.skill)}
      ${renderSeries(mapB, "#b4501a", detailB.skill)}
      <text x="${padLeft}" y="${height - 10}" fill="#545a61" font-size="14">${firstDate}</text>
      <text x="${width - padRight}" y="${height - 10}" text-anchor="end" fill="#545a61" font-size="14">${lastDate}</text>
    </svg>
  `;
}
