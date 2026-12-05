"use client";

// Lag over time: two small multiples (panel clock, receipt clock) on one shared y-scale, never two scales on one
// plot. Drawn with Chart.js.
// Marks per the dataviz method: 2px lines, >= 8px points with a 2px surface ring, hairline grid, legend in HTML
// above, selective direct labels (the cold path only), hover readout, table view in HTML.
import { useEffect, useRef } from "react";
import Chart from "chart.js/auto";
import { PALETTE } from "@/lib/chartPalette";
import styles from "@/components/ui/ui.module.css";

const fmtTime = (ms) => new Date(ms).toISOString().slice(11, 16);
const css = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

// Direct label for cold-path points and a labelled zero line when any value is negative.
const annotate = {
  id: "lagAnnotate",
  afterDatasetsDraw(chart) {
    const { ctx, chartArea, scales } = chart;
    ctx.save();
    ctx.font = `12px ${css("--via-font-family-default", "sans-serif")}`;
    ctx.fillStyle = PALETTE.textSecondary;
    chart.data.datasets.forEach((ds, i) => {
      if (ds._role !== "cold") return;
      chart.getDatasetMeta(i).data.forEach((pt, j) => {
        ctx.fillText(`cold path ${Math.round(ds.data[j].y).toLocaleString()} ms`, pt.x + 8, pt.y - 8);
      });
    });
    if (chart.options._hasNegative && scales.y.min < 0) {
      const y0 = scales.y.getPixelForValue(0);
      ctx.strokeStyle = PALETTE.warning;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(chartArea.left, y0);
      ctx.lineTo(chartArea.right, y0);
      ctx.stroke();
      ctx.fillStyle = PALETTE.warning;
      ctx.fillText("below 0: source clock ahead", chartArea.left + 6, y0 + 14);
    }
    ctx.restore();
  },
};

function datasets(data, clock) {
  const lagKey = clock === "commit" ? "commit_lag_ms" : "merge_lag_ms";
  const ring = PALETTE.surface;
  const pts = data.points.filter((p) => p[lagKey] !== null && p[lagKey] !== undefined);
  const xy = (p) => ({ x: Date.parse(p.wall_time), y: p[lagKey], p });
  const point = (role, color, filter, hollow) => ({
    _role: role, type: "scatter", order: 1,
    data: pts.filter(filter).map(xy),
    pointRadius: 4, pointHoverRadius: 6, pointHitRadius: 12,
    pointBackgroundColor: hollow ? ring : color, pointBorderColor: hollow ? color : ring, pointBorderWidth: 2,
  });
  // Each bucket is a horizontal segment spanning its window [start, start + bin): the percentile covers those
  // minutes, not an instant. A gap (null) separates buckets, so no line implies a trend through missing data.
  const line = (role, key, color) => {
    const series = [];
    for (const b of data.buckets.filter((b) => b[`${clock}_${key}`] !== null)) {
      const x = Date.parse(b.bucket), y = b[`${clock}_${key}`];
      series.push({ x, y, b }, { x: x + data.bin_ms, y, b }, { x: x + data.bin_ms, y: null });
    }
    return {
      _role: role, type: "line", order: 0, data: series, spanGaps: false,
      borderColor: color, borderWidth: 2, pointRadius: 0, pointHitRadius: 10,
      tension: 0, borderJoinStyle: "round", borderCapStyle: "round",
    };
  };
  return [
    line("p95", "p95", PALETTE.p95),
    line("p50", "p50", PALETTE.p50),
    point("arrival", PALETTE.point, (p) => !p.cold && !p.late && !p.source_clock_ahead && !p.induced_downtime),
    point("late", PALETTE.point, (p) => p.late && !p.cold && !p.source_clock_ahead && !p.induced_downtime, true),
    { ...point("induced", PALETTE.induced, (p) => p.induced_downtime && !p.source_clock_ahead, true), pointStyle: "rectRot", pointRadius: 5 },
    point("ahead", PALETTE.warning, (p) => p.source_clock_ahead),
    point("cold", PALETTE.cold, (p) => p.cold && !p.source_clock_ahead),
  ];
}

function tooltipLabel(item) {
  const raw = item.raw;
  const role = item.dataset._role;
  if (raw.b) return `${role} ${Math.round(raw.y).toLocaleString()} ms (bucket n=${raw.b.n})`;
  const flags = [raw.p.cold && "cold path", raw.p.late && "late", raw.p.induced_downtime && "induced downtime (harness stop)",
    raw.p.source_clock_ahead && "source clock ahead"].filter(Boolean);
  return `${Math.round(raw.y).toLocaleString()} ms · ${raw.p.subscriber_id}${flags.length ? " · " + flags.join(", ") : ""}`;
}

function options(data) {
  const values = data.points.flatMap((p) => [p.commit_lag_ms, p.merge_lag_ms]).filter((v) => v !== null && v !== undefined);
  const hasNegative = values.some((v) => v < 0);
  // Lag spans orders of magnitude (tens of ms steady, seconds after a stop): log scale when every value is
  // positive; linear when any is negative, because "source clock ahead" must stay visible below zero.
  const logScale = values.length > 0 && !hasNegative && values.every((v) => v > 0);
  // Log bounds at whole powers of ten so the extremes are never clipped (grace does not apply to log axes).
  const logMin = logScale ? Math.pow(10, Math.floor(Math.log10(Math.min(...values)))) : undefined;
  const logMax = logScale ? Math.pow(10, Math.ceil(Math.log10(Math.max(...values) * 1.05))) : undefined;
  const text = PALETTE.textSecondary;
  return {
    _hasNegative: hasNegative,
    animation: false, maintainAspectRatio: false, parsing: false,
    interaction: { mode: "nearest", intersect: false },
    plugins: {
      legend: { display: false }, // the HTML legend above carries identity for both charts
      tooltip: {
        backgroundColor: PALETTE.tooltip, titleColor: PALETTE.surface, bodyColor: PALETTE.surface,
        callbacks: {
          title: (items) => (items.length ? new Date(items[0].raw.x).toISOString().replace("T", " ").slice(0, 19) + " UTC" : ""),
          label: tooltipLabel,
        },
      },
    },
    scales: {
      x: { type: "linear", grid: { color: PALETTE.grid, lineWidth: 1 }, border: { color: PALETTE.grid },
        ticks: { color: text, callback: fmtTime, maxTicksLimit: 8 } },
      y: { type: logScale ? "logarithmic" : "linear", beginAtZero: !logScale, grace: logScale ? undefined : "5%", min: logMin, max: logMax,
        grid: { color: PALETTE.grid, lineWidth: 1 }, border: { color: PALETTE.grid },
        title: { display: true, text: logScale ? "ms (log scale)" : "ms", color: text },
        ticks: { color: text, autoSkip: true,
          callback: (v) => (logScale && ![1, 2, 5].includes(Number(String(v)[0])) ? "" : Number(v).toLocaleString()) } },
    },
  };
}

function LagChart({ data, clock, label }) {
  const canvas = useRef(null);
  useEffect(() => {
    const chart = new Chart(canvas.current, { data: { datasets: datasets(data, clock) }, plugins: [annotate], options: options(data) });
    return () => chart.destroy();
  }, [data, clock]);
  return (
    <div className={styles.chartBox}>
      <canvas ref={canvas} id={`chart-${clock}`} role="img" aria-label={label} />
    </div>
  );
}

export default function LagCharts({ data }) {
  return (
    <div className={styles.charts}>
      <figure style={{ margin: 0 }}>
        <figcaption className={styles.chartTitle}>Panel clock: change-stream wallTime − event_time</figcaption>
        <LagChart data={data} clock="commit" label="Lag over time, panel clock" />
      </figure>
      <figure style={{ margin: 0 }}>
        <figcaption className={styles.chartTitle}>Receipt clock: merge_time − event_time</figcaption>
        <LagChart data={data} clock="merge" label="Lag over time, receipt clock" />
      </figure>
    </div>
  );
}
