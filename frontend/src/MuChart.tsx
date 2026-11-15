import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { MuView } from "./types";

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

// Fases distinguidas por traço e por tom de cinza, não só por cor (M3-RQ-04).
const PHASE_STYLE: Record<string, { color: string; type: "solid" | "dashed" | "dotted" }> = {
  A: { color: "#1f2a30", type: "solid" },
  B: { color: "#4f6672", type: "dashed" },
  C: { color: "#7d939e", type: "dotted" },
};

interface Props {
  mu: MuView;
  serverTimeMs: number;
  historySeconds: number;
}

export function MuChart({ mu, serverTimeMs, historySeconds }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const instance = echarts.init(host.current!);
    chart.current = instance;
    instance.setOption({
      animation: false,
      grid: { left: 48, right: 16, top: 30, bottom: 28 },
      legend: { top: 0, right: 0, textStyle: { color: "#3a4a52" } },
      tooltip: { trigger: "axis", valueFormatter: (v: number) => `${v.toFixed(2)} A` },
      xAxis: { type: "time", splitNumber: 4, axisLabel: { color: "#52646f", hideOverlap: true } },
      yAxis: {
        type: "value",
        name: "I RMS (A)",
        min: 0,
        nameTextStyle: { color: "#52646f" },
        axisLabel: { color: "#52646f" },
        splitLine: { lineStyle: { color: "#d6dde0" } },
      },
    });
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(host.current!);
    return () => {
      observer.disconnect();
      instance.dispose();
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption({
      xAxis: { min: serverTimeMs - historySeconds * 1000, max: serverTimeMs },
      series: Object.entries(mu.channels).map(([channel, points]) => ({
        id: channel,
        name: `Fase ${channel}`,
        type: "line",
        showSymbol: false,
        data: points,
        lineStyle: { width: 1.6, ...PHASE_STYLE[channel] },
        itemStyle: { color: PHASE_STYLE[channel]?.color },
      })),
    });
  }, [mu, serverTimeMs, historySeconds]);

  return <div ref={host} className="chart" />;
}
