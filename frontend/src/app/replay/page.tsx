'use client';

import { useEffect } from 'react';
import { Chart } from '@/components/Chart';
import { OrderPanel } from '@/components/OrderPanel';
import { useReplayStore } from '@/stores/replayStore';

export default function ReplayPage() {
  const { 
    pair, timeframe, replayMode, status, playbackSpeed, setReplayMode, currentIndex, candles 
  } = useReplayStore();

  const TIMEFRAME_MULTIPLIER = { '1m': 1, '5m': 5, '15m': 15, '30m': 30, '1h': 60, '4h': 240, '1d': 1440 }[timeframe] || 1;
  const barIndex = currentIndex * TIMEFRAME_MULTIPLIER;
  const currentCandle = candles[barIndex];

  useEffect(() => {
    if (!replayMode) {
      setReplayMode(true);
    }
  }, [replayMode, setReplayMode]);

  // Auto-advance when playing
  useEffect(() => {
    if (status !== 'playing' || !replayMode) return;

    const intervalMs = Math.max(100, 1000 / playbackSpeed);
    const interval = setInterval(() => {
      const store = useReplayStore.getState();
      const { currentIndex: idx, candles: cls } = store;
      if (idx >= cls.length - 1) {
        store.togglePlayback?.();
        return;
      }
      store.setCurrentIndex(idx + 1);
    }, intervalMs);

    return () => clearInterval(interval);
  }, [status, replayMode, playbackSpeed]);

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      <div className="bg-[#1e222d] px-4 py-2 text-xs font-mono text-gray-400 border-b border-[#2a2e39]">
        Bar #{currentIndex} ({timeframe}): O={currentCandle?.open.toFixed(2)} H={currentCandle?.high.toFixed(2)} L={currentCandle?.low.toFixed(2)} C={currentCandle?.close.toFixed(2)} | rawIndex={barIndex}
      </div>
      <Chart pair={pair} timeframe={timeframe} height={500} />
      <OrderPanel />
    </div>
  );
}