'use client';

import { useEffect, useRef, useMemo } from 'react';
import { createChart, CandlestickSeries, CandlestickData, Time, ISeriesApi, MouseEventParams, LineSeries } from 'lightweight-charts';
import { useReplayStore, CandleData } from '@/stores/replayStore';

interface ChartProps {
  pair: string;
  timeframe: string;
  height?: number;
  onCrosshairMove?: (candle: CandleData | null) => void;
  onOpenReplayModal?: () => void;
}

const TIMEFRAME_MINUTES: Record<string, number> = {
  '1m': 1, '5m': 5, '15m': 15, '30m': 30, '1h': 60, '2h': 120,
  '4h': 240, '6h': 360, '12h': 720, '1D': 1440, '1W': 10080, '1M': 43200,
};

function aggregateCandles(candles: CandleData[], timeframe: string): CandleData[] {
  const minutes = TIMEFRAME_MINUTES[timeframe] || 60;
  if (!candles.length) return candles;
  
  // Remove duplicates by time first
  const uniqueMap = new Map<string, CandleData>();
  for (const c of candles) {
    uniqueMap.set(c.time, c);
  }
  const sorted = [...uniqueMap.values()].sort((a, b) => new Date(a.time).getTime() - new Date(b.time).getTime());
  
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
      currentBucket = { time: bucketTime, open: candle.open, high: candle.high, low: candle.low, close: candle.close, volume: candle.volume };
    }
  }
  if (currentBucket) aggregated.push(currentBucket);
  return aggregated;
}

function candleToChartData(candles: CandleData[]): CandlestickData<Time>[] {
  return candles.map((candle) => ({
    time: Math.floor(new Date(candle.time).getTime() / 1000) as Time,
    open: candle.open, high: candle.high, low: candle.low, close: candle.close,
  }));
}

export function Chart({ pair, timeframe, height = 500, onCrosshairMove, onOpenReplayModal }: ChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<any>(null);
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const lineSeriesRef = useRef<any>(null);
  const priceLinesRef = useRef<any[]>([]);
  const positionLinesRef = useRef<any[]>([]);
  const isInitialized = useRef(false);

  const { candles, fetchChartData, isLoading, setFocusedCandle, replayMode, currentIndex, setCurrentIndex, setReplayMode, positions, timeframe: tf } = useReplayStore();

  const processedData = useMemo(() => {
    const aggregated = aggregateCandles(candles, timeframe);
    if (!replayMode) return candleToChartData(aggregated);
    return candleToChartData(aggregated.slice(0, currentIndex + 1));
  }, [candles, timeframe, replayMode, currentIndex]);

  const allCandles = useMemo(() => aggregateCandles(candles, timeframe), [candles, timeframe]);

  const openPositions = useMemo(() => {
    if (!replayMode) return [];
    return positions.filter(p => !p.closed_at);
  }, [positions, replayMode]);

  const closedPositions = useMemo(() => {
    if (!replayMode) return [];
    return positions.filter(p => p.closed_at);
  }, [positions, replayMode]);

  const getCandleIndexByTime = (isoTime: string): number => {
    const targetTime = new Date(isoTime).getTime();
    return allCandles.findIndex(c => Math.abs(new Date(c.time).getTime() - targetTime) < 60000 * 10);
  };

  useEffect(() => { fetchChartData(pair, timeframe); }, [pair, timeframe, fetchChartData]);

  useEffect(() => {
    if (!containerRef.current || isInitialized.current) return;
    isInitialized.current = true;

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height,
      layout: { background: { color: '#131722' }, textColor: '#d1d4dc' },
      grid: { vertLines: { color: '#242832' }, horzLines: { color: '#242832' } },
      crosshair: { mode: 0 },
      timeScale: { borderColor: '#2a2e39', timeVisible: true, secondsVisible: false },
      rightPriceScale: { borderColor: '#2a2e39' },
    });

    const series = chart.addSeries(CandlestickSeries, {
      upColor: '#26a69a', downColor: '#ef5350',
      borderUpColor: '#26a69a', borderDownColor: '#ef5350',
      wickUpColor: '#26a69a', wickDownColor: '#ef5350',
    });

    const lineSeries = chart.addSeries(LineSeries, { color: '#2962ff', lineWidth: 2, lineStyle: 2, crosshairMarkerVisible: false, lastValueVisible: false, priceLineVisible: false });

    chartRef.current = chart;
    seriesRef.current = series;
    lineSeriesRef.current = lineSeries;

    if (processedData.length > 0) {
      series.setData(processedData);
      chart.timeScale().fitContent();
    }

    const handleCrosshairMove = (param: MouseEventParams) => {
      const data = param.seriesData?.get(series);
      if (!data || !('open' in data)) {
        setFocusedCandle(null);
        onCrosshairMove?.(null);
        return;
      }
      
      const ohlcData = data as CandlestickData<Time>;
      let candleIndex = -1;
      const dataTime = ohlcData.time as number;
      for (let i = 0; i < candles.length; i++) {
        if (Math.floor(new Date(candles[i].time).getTime() / 1000) === dataTime) {
          candleIndex = i;
          break;
        }
      }

      if (replayMode && candleIndex >= 0) {
        setCurrentIndex(candleIndex);
      } else if (!replayMode) {
        const candle: CandleData = {
          time: new Date((ohlcData.time as number) * 1000).toISOString(),
          open: ohlcData.open,
          high: ohlcData.high,
          low: ohlcData.low,
          close: ohlcData.close,
          volume: 0,
        };
        setFocusedCandle(candle);
        onCrosshairMove?.(candle);
      }
    };

    chart.subscribeCrosshairMove(handleCrosshairMove);

    containerRef.current?.addEventListener('dblclick', () => {
      if (onOpenReplayModal) {
        setReplayMode(true);
        onOpenReplayModal();
      }
    });

    const handleClick = (param: MouseEventParams) => {
      if (replayMode && param.time) {
        const clickTime = param.time as number;
        for (let i = 0; i < candles.length; i++) {
          if (Math.floor(new Date(candles[i].time).getTime() / 1000) === clickTime) {
            setCurrentIndex(i);
            break;
          }
        }
      }
    };

    chart.subscribeClick(handleClick);

    const resizeObserver = new ResizeObserver((entries) => {
      const { width, height } = entries[0].contentRect;
      if (width > 0 && height > 0) chart.applyOptions({ width, height });
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      try { (chart as any).destroy(); } catch (e) {}
    };
  }, []);

  useEffect(() => {
    if (seriesRef.current && processedData.length > 0) {
      seriesRef.current.setData(processedData);
      chartRef.current?.timeScale().fitContent();
    }
  }, [processedData]);

  // Add/remove price lines and markers for positions
  useEffect(() => {
    if (!seriesRef.current || !chartRef.current) return;

    priceLinesRef.current.forEach((line: any) => {
      if (line && typeof line.destroy === 'function') {
        line.destroy();
      }
    });
    priceLinesRef.current = [];

    positionLinesRef.current.forEach((ls: any) => {
      if (ls) ls.remove();
    });
    positionLinesRef.current = [];

    if (!replayMode) return;

    if (openPositions.length === 0 && closedPositions.length === 0) return;

    const markers: any[] = [];

    openPositions.forEach((pos) => {
      const openLine = seriesRef.current?.createPriceLine({
        price: pos.entry_price,
        color: pos.side === 'buy' ? '#26a69a' : '#ef5350',
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `Open: ${pos.entry_price.toFixed(2)}`,
      });
      if (openLine) priceLinesRef.current.push(openLine);

      const openIndex = getCandleIndexByTime(pos.opened_at);
      if (openIndex >= 0 && openIndex < allCandles.length) {
        markers.push({
          time: Math.floor(new Date(allCandles[openIndex].time).getTime() / 1000) as Time,
          position: 'aboveBar' as const,
          color: pos.side === 'buy' ? '#26a69a' : '#ef5350',
          shape: 'circle' as const,
          text: pos.side.toUpperCase(),
        });
      }

      if (pos.take_profit) {
        const tpLine = seriesRef.current?.createPriceLine({
          price: pos.take_profit,
          color: '#26a69a',
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: `TP: ${pos.take_profit.toFixed(2)}`,
        });
        if (tpLine) priceLinesRef.current.push(tpLine);
      }

      if (pos.stop_loss) {
        const slLine = seriesRef.current?.createPriceLine({
          price: pos.stop_loss,
          color: '#ef5350',
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: `SL: ${pos.stop_loss.toFixed(2)}`,
        });
        if (slLine) priceLinesRef.current.push(slLine);
      }
    });

    closedPositions.forEach((pos) => {
      if (!pos.closed_price) return;

      const openIndex = getCandleIndexByTime(pos.opened_at);
      const closeIndex = pos.closed_at ? getCandleIndexByTime(pos.closed_at) : -1;

      if (openIndex >= 0 && openIndex < allCandles.length && closeIndex >= 0 && closeIndex < allCandles.length) {
        const openTime = Math.floor(new Date(allCandles[openIndex].time).getTime() / 1000);
        const closeTime = Math.floor(new Date(allCandles[closeIndex].time).getTime() / 1000);

        const lineSeries = chartRef.current.addSeries(LineSeries, {
          color: pos.side === 'buy' ? '#26a69a' : '#ef5350',
          lineWidth: 2,
          lineStyle: 2,
          crosshairMarkerVisible: false,
          priceLineVisible: false,
        });

        lineSeries.setData([
          { time: openTime as Time, value: pos.entry_price },
          { time: closeTime as Time, value: pos.closed_price },
        ]);

        positionLinesRef.current.push(lineSeries);

        markers.push({
          time: openTime as Time,
          position: 'aboveBar' as const,
          color: pos.side === 'buy' ? '#26a69a' : '#ef5350',
          shape: 'circle' as const,
          text: pos.side.toUpperCase(),
        });

        markers.push({
          time: closeTime as Time,
          position: 'belowBar' as const,
          color: pos.realized_pnl >= 0 ? '#26a69a' : '#ef5350',
          shape: 'circle' as const,
          text: pos.realized_pnl >= 0 ? `+${pos.realized_pnl.toFixed(0)}` : pos.realized_pnl.toFixed(0),
        });
      }
    });

    if (markers.length > 0) {
      seriesRef.current.setMarkers(markers);
    }
  }, [replayMode, openPositions, closedPositions, candles]);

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