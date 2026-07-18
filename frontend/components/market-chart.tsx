"use client";

import { useEffect, useRef } from "react";
import { CandlestickSeries, ColorType, createChart, HistogramSeries, UTCTimestamp } from "lightweight-charts";

export type Candle = {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

export function MarketChart({ candles }: { candles: Candle[] }) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!container.current || candles.length === 0) return;
    const chart = createChart(container.current, {
      width: container.current.clientWidth,
      height: 330,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#7f8b9f",
        fontFamily: "var(--font-sans)",
      },
      grid: {
        vertLines: { color: "rgba(142, 160, 185, 0.07)" },
        horzLines: { color: "rgba(142, 160, 185, 0.07)" },
      },
      rightPriceScale: { borderColor: "rgba(142, 160, 185, 0.12)" },
      timeScale: { borderColor: "rgba(142, 160, 185, 0.12)", timeVisible: true },
      crosshair: { vertLine: { color: "#607086" }, horzLine: { color: "#607086" } },
    });
    const series = chart.addSeries(CandlestickSeries, {
      upColor: "#20c997",
      downColor: "#f15b75",
      borderUpColor: "#20c997",
      borderDownColor: "#f15b75",
      wickUpColor: "#20c997",
      wickDownColor: "#f15b75",
    });
    series.setData(candles.map(({ volume: _volume, time, ...candle }) => ({ ...candle, time: time as UTCTimestamp })));
    const volume = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "volume",
    });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    volume.setData(
      candles.map((item) => ({
        time: item.time as UTCTimestamp,
        value: item.volume,
        color: item.close >= item.open ? "rgba(32, 201, 151, .24)" : "rgba(241, 91, 117, .22)",
      })),
    );
    chart.timeScale().fitContent();
    const observer = new ResizeObserver(() => {
      if (container.current) chart.applyOptions({ width: container.current.clientWidth });
    });
    observer.observe(container.current);
    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [candles]);

  return <div className="market-chart" ref={container} />;
}
