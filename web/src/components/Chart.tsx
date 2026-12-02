"use client";
import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart, ScatterChart } from "echarts/charts";
import { GridComponent, TooltipComponent, LegendComponent, MarkAreaComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { Chart as C } from "@/lib/api";
echarts.use([BarChart, LineChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent, MarkAreaComponent, CanvasRenderer]);
const COL = ["#5fd6c7", "#e8b84a", "#fad1ff", "#f2796f", "#a8ecff", "#cbfffc"];

export default function ChartView({ chart }: { chart: C }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return; const ch = echarts.init(ref.current, undefined, { renderer: "canvas" });
    const txt = { color: "#bbc7c6", fontFamily: "Inter Variable, system-ui" };
    const base: any = { textStyle: txt, grid: { left: chart.type === "hbar" ? 120 : 48, right: 20, top: 28, bottom: 36, containLabel: false }, tooltip: { trigger: chart.type === "scatter" ? "item" : "axis", backgroundColor: "#003734", borderColor: "rgba(255,255,255,.16)", textStyle: { color: "#edfffe" } },
      legend: chart.series.length > 1 ? { top: 0, textStyle: txt } : undefined, color: COL, animation: false };
    let opt: any;
    if (chart.type === "scatter") opt = { ...base, xAxis: { type: "value", name: chart.x_label, nameTextStyle: txt, axisLabel: txt, splitLine: { lineStyle: { color: "rgba(255,255,255,.07)" } } }, yAxis: { type: "value", name: chart.y_label, nameTextStyle: txt, axisLabel: txt, splitLine: { lineStyle: { color: "rgba(255,255,255,.07)" } } }, series: chart.series.map(s => ({ type: "scatter", name: s.name, data: s.data, symbolSize: 5, itemStyle: { opacity: 0.7 } })) };
    else {
      const cat = { type: "category", data: chart.categories, axisLabel: { ...txt, hideOverlap: true, interval: chart.type === "line" ? Math.max(0, Math.floor(chart.categories.length / 8)) : 0 }, axisLine: { lineStyle: { color: "rgba(255,255,255,.16)" } } };
      const val = { type: "value", name: chart.y_label, nameTextStyle: txt, axisLabel: txt, splitLine: { lineStyle: { color: "rgba(255,255,255,.07)" } } };
      opt = { ...base, xAxis: chart.type === "hbar" ? val : cat, yAxis: chart.type === "hbar" ? cat : val,
        series: chart.series.map((s, i) => ({ type: chart.type === "line" ? "line" : "bar", name: s.name, data: s.data, showSymbol: false, smooth: false, lineStyle: { width: 1.6 }, itemStyle: chart.type === "line" ? undefined : { borderRadius: 3 }, barMaxWidth: 34,
          markArea: i === 0 && chart.bands.length ? { silent: true, itemStyle: { color: "rgba(232,184,74,.16)" }, data: chart.bands.map(b => [{ xAxis: b.from }, { xAxis: b.to }]) } : undefined })) };
    }
    ch.setOption(opt); const ro = new ResizeObserver(() => ch.resize()); ro.observe(ref.current); return () => { ro.disconnect(); ch.dispose(); };
  }, [chart]);
  return <figure style={{ margin: 0 }}><figcaption className="t-label" style={{ marginBottom: 4 }}>{chart.title}</figcaption>
    <div ref={ref} style={{ height: chart.type === "hbar" ? Math.max(160, 26 * chart.categories.length + 40) : 220 }} role="img" aria-label={`${chart.title}. ${chart.categories.slice(0, 6).map((c, i) => `${c}: ${chart.series[0]?.data[i]}`).join("; ")}`} />
    {chart.note && <div className="t-meta">{chart.note}</div>}</figure>;
}
