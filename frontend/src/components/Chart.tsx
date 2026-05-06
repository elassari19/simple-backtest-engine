'use client';

import { useEffect, useRef, useMemo } from 'react';
import { createChart, CandlestickSeries, CandlestickData, Time, ISeriesApi } from 'lightweight-charts';
import { useReplayStore, CandleData } from '@/stores/replayStore';

interface ChartProps {
  pair: string;
  timeframe: string;
  height?: number;
  onCrosshairMove?: (candle: CandleData | null) => void;
}

const TIMEFRAME_MINUTES: Record<string, number> = {
  '1m': 1,
  '5m': 5,
  '15m': 15,
  '30m': 30,
  '1h': 60,
  '2h': 120,
  '4h': 240,
  '6h': 360,
  '12h': 720,
  '1D': 1440,
  '1W': 10080,
  '1M': 43200,
};

function aggregateCandles(candles: CandleData[], timeframe: string): CandleData[] {
  const minutes = TIMEFRAME_MINUTES[timeframe] || 60;
  
  if (!candles.length) return candles;
  
  const sorted = [...candles].sort((a, b) => 
    new Date(a.time).getTime() - new Date(b.time).getTime()
  );
  
  if (minutes <= 1) return sorted;

  const aggregated: CandleData[] = [];
  let currentBucket: CandleData | null = null;

  for (const candle of sorted) {
    if (!candle.time) continue;

    const candleTime = new Date(candle.time).getTime();
    const bucketTimeMs = Math.floor(candleTime / (minutes * 60000)) * (minutes * 60000);
    const bucketTime = new Date(bucketTimeMs).toISOString();

    if (currentBucket && currentBucket.time === bucketTime) {
      currentBucket.high = Math.max(currentBucket.high, candle.high);
      currentBucket.low = Math.min(currentBucket.low, candle.low);
      currentBucket.close = candle.close;
      currentBucket.volume += candle.volume;
    } else {
      if (currentBucket) aggregated.push(currentBucket);
      currentBucket = {
        time: bucketTime,
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
        volume: candle.volume,
      };
    }
  }

  if (currentBucket) aggregated.push(currentBucket);
  return aggregated;
}

function candleToChartData(candles: CandleData[]): CandlestickData<Time>[] {
  return candles.map((candle) => ({
    time: Math.floor(new Date(candle.time).getTime() / 1000) as Time,
    open: candle.open,
    high: candle.high,
    low: candle.low,
    close: candle.close,
  }));
}

export function Chart({ pair, timeframe, height = 500, onCrosshairMove }: ChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ReturnType<typeof createChart> | null>(null);
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const isInitialized = useRef(false);

  const { candles, fetchChartData, isLoading, setFocusedCandle } = useReplayStore();

  const processedData = useMemo(() => {
    return candleToChartData(aggregateCandles(candles, timeframe));
  }, [candles, timeframe]);

  useEffect(() => {
    fetchChartData(pair, timeframe);
  }, [pair, timeframe, fetchChartData]);

  useEffect(() => {
    if (!containerRef.current || isInitialized.current) return;
    isInitialized.current = true;

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height,
      layout: {
        background: { color: '#131722' },
        textColor: '#d1d4dc',
      },
      grid: {
        vertLines: { color: '#242832' },
        horzLines: { color: '#242832' },
      },
      crosshair: {
        mode: 0,
      },
      timeScale: {
        borderColor: '#2a2e39',
        timeVisible: true,
        secondsVisible: false,
      },
      rightPriceScale: { borderColor: '#2a2e39' },
    });

    const series = chart.addSeries(CandlestickSeries, {
      upColor: '#26a69a',
      downColor: '#ef5350',
      borderUpColor: '#26a69a',
      borderDownColor: '#ef5350',
      wickUpColor: '#26a69a',
      wickDownColor: '#ef5350',
    });

    chartRef.current = chart;
    seriesRef.current = series;

    if (processedData.length > 0) {
      series.setData(processedData);
      chart.timeScale().fitContent();
    }

    const handleCrosshairMove = (param: unknown) => {
      const p = param as { seriesData?: Map<ISeriesApi<'Candlestick'>, CandlestickData> };
      if (!p.seriesData) {
        setFocusedCandle(null);
        onCrosshairMove?.(null);
        return;
      }
      const data = p.seriesData.get(series);
      if (data) {
        const candle: CandleData = {
          time: new Date((data.time as number) * 1000).toISOString(),
          open: data.open,
          high: data.high,
          low: data.low,
          close: data.close,
          volume: 0,
        };
        setFocusedCandle(candle);
        onCrosshairMove?.(candle);
      } else {
        setFocusedCandle(null);
        onCrosshairMove?.(null);
      }
    };

    chart.subscribeCrosshairMove(handleCrosshairMove);

    const resizeObserver = new ResizeObserver((entries) => {
      const { width, height } = entries[0].contentRect;
      if (width > 0 && height > 0) {
        chart.applyOptions({ width, height });
      }
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      (chart as unknown as { destroy: () => void }).destroy();
    };
  }, []);

  useEffect(() => {
    if (seriesRef.current && processedData.length > 0) {
      seriesRef.current.setData(processedData);
      chartRef.current?.timeScale().fitContent();
    }
  }, [processedData]);

  return (
    <div ref={containerRef} className="w-full relative" style={{ height }}>
      {isLoading && candles.length === 0 && (
        <div className="absolute inset-0 flex items-center justify-center bg-[#131722]/80 z-10">
          <div className="flex items-center gap-2 text-gray-400">
            <svg className="w-5 h-5 animate-spin" fill="none" viewBox="0 0 24 24">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
            </svg>
            Loading...
          </div>
        </div>
      )}
    </div>
  );
}

export { aggregateCandles, candleToChartData };