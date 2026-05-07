'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { useReplayStore } from '@/stores/replayStore';

const SPEED_OPTIONS = [0.1, 0.25, 0.5, 1, 2, 4, 8, 10];
const TIMEFRAMES = ['1m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1D', '1W', '1M'];

export default function ReplayLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [orderAmount, setOrderAmount] = useState('0.001');
  const [orderTp, setOrderTp] = useState('');
  const [orderSl, setOrderSl] = useState('');
  const [isEditingBalance, setIsEditingBalance] = useState(false);
  
  const {
    replayMode,
    currentIndex,
    candles,
    playbackSpeed,
    status,
    balance,
    initialBalance,
    unrealizedPnl,
    realizedPnl,
    setReplayMode,
    setCurrentIndex,
    setPlaybackSpeed,
    togglePlayback,
    goToStart,
    goToEnd,
    stepForward,
    stepBackward,
    fetchChartData,
    pair,
    timeframe,
    setTimeframe,
    positions,
    setPair,
    openPosition,
    setInitialBalance,
  } = useReplayStore();

  const [balanceInput, setBalanceInput] = useState(initialBalance.toString());

  const TIMEFRAME_MULTIPLIER = { '1m': 1, '5m': 5, '15m': 15, '30m': 30, '1h': 60, '4h': 240, '1d': 1440 }[timeframe] || 1;
  const candleIndex = currentIndex * TIMEFRAME_MULTIPLIER;
  const currentCandle = candles[candleIndex];
  const openPositions = positions.filter(p => !p.closed_at);
  const computedUnrealized = openPositions.reduce((sum, pos) => {
    if (!currentCandle) return sum;
    const pnl = pos.side === 'buy'
      ? (currentCandle.close - pos.entry_price) * pos.amount
      : (pos.entry_price - currentCandle.close) * pos.amount;
    return sum + pnl;
  }, 0);

  const totalRealized = positions
    .filter(p => p.closed_at)
    .reduce((sum, p) => sum + p.realized_pnl, 0) + realizedPnl;

  const progress = candles.length > 0 ? ((currentIndex + 1) / candles.length * 100).toFixed(1) : '0';

  // Auto-enable replay mode when on replay page
  useEffect(() => {
    if (!replayMode) {
      setReplayMode(true);
    }
  }, [replayMode, setReplayMode]);

  const handleTogglePlay = () => {
    togglePlayback();
  };

  const handleSpeedChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    setPlaybackSpeed(parseFloat(e.target.value));
  };

  const handleTimeframeChange = (tf: string) => {
    setTimeframe(tf);
    fetchChartData(pair, tf);
  };

  const handleBack = () => {
    setReplayMode(false);
    router.push('/');
  };

  return (
    <div className="flex h-screen bg-[#131722] text-white">
      {/* Left Sidebar */}
      <aside className="w-60 bg-[#1e222d] border-r border-[#2a2e39] flex flex-col">
        {/* Back Button */}
        <div className="p-3 border-b border-[#2a2e39]">
          <button
            onClick={handleBack}
            className="flex items-center gap-2 w-full px-3 py-2 rounded hover:bg-[#2a2e39] transition-colors text-gray-400 hover:text-white"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
            <span>Back to Chart</span>
          </button>
        </div>

        {/* Playback Controls */}
        <div className="p-3 border-b border-[#2a2e39]">
          <h3 className="text-xs text-gray-400 uppercase mb-3">Playback</h3>
          
          <div className="flex items-center justify-center gap-2 mb-3">
            <button
              onClick={goToStart}
              className="p-2 hover:bg-[#2a2e39] rounded transition-colors"
              title="Go to start"
            >
              <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                <path d="M6 6h2v12H6zm3.5 6l8.5 6V6z" />
              </svg>
            </button>
            
            <button
              onClick={stepBackward}
              className="p-2 hover:bg-[#2a2e39] rounded transition-colors"
              title="Step backward"
            >
              <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                <path d="M6 6h2v12H6zm1.5 6V6l8 6-8 6V12h2V12z" />
              </svg>
            </button>
            
            <button
              onClick={handleTogglePlay}
              className={`p-3 rounded-full transition-colors ${
                status === 'playing' 
                  ? 'bg-[#2962ff]' 
                  : 'bg-[#26a69a] hover:bg-[#1e8880]'
              }`}
              title={status === 'playing' ? 'Pause' : 'Play'}
            >
              {status === 'playing' ? (
                <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z" />
                </svg>
              ) : (
                <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M8 5v14l11-7z" />
                </svg>
              )}
            </button>
            
            <button
              onClick={stepForward}
              className="p-2 hover:bg-[#2a2e39] rounded transition-colors"
              title="Step forward"
            >
              <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                <path d="M6 18l8.5-6L6 6v12zm8.5-6V6l-8.5 6L14.5 12z" />
              </svg>
            </button>
            
            <button
              onClick={goToEnd}
              className="p-2 hover:bg-[#2a2e39] rounded transition-colors"
              title="Go to end"
            >
              <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                <path d="M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z" />
              </svg>
            </button>
          </div>

          {/* Progress Bar */}
          <div className="mb-3">
            <div className="flex justify-between text-xs text-gray-400 mb-1">
              <span>Bar {currentIndex + 1} / {candles.length}</span>
              <span>{progress}%</span>
            </div>
            <div className="h-1 bg-[#2a2e39] rounded overflow-hidden">
              <div 
                className="h-full bg-[#2962ff] transition-all"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>

          {/* Speed */}
          <div className="flex items-center gap-2">
            <span className="text-xs text-gray-400">Speed:</span>
            <select
              value={playbackSpeed}
              onChange={handleSpeedChange}
              className="flex-1 bg-[#2a2e39] border-none rounded px-2 py-1 text-sm"
            >
              {SPEED_OPTIONS.map((s) => (
                <option key={s} value={s}>{s}x</option>
              ))}
            </select>
          </div>
        </div>

        {/* Timeframe */}
        <div className="p-3 border-b border-[#2a2e39]">
          <h3 className="text-xs text-gray-400 uppercase mb-2">Timeframe</h3>
          <div className="grid grid-cols-4 gap-1">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                onClick={() => handleTimeframeChange(tf)}
                className={`px-2 py-1 rounded text-xs ${
                  tf === timeframe
                    ? 'bg-[#2962ff]'
                    : 'bg-[#2a2e39] hover:bg-[#3a3f4b]'
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
        </div>

        <div className="p-3">
          <h3 className="text-xs text-gray-400 uppercase mb-2">Actions</h3>
          <button 
            onClick={() => {
              const amt = parseFloat(orderAmount) || 0.001;
              if (currentCandle) {
                openPosition({
                  symbol: pair,
                  side: 'buy',
                  amount: amt,
                  entry_price: currentCandle.close,
                  opened_at: new Date().toISOString(),
                  stop_loss: orderSl ? parseFloat(orderSl) : null,
                  take_profit: orderTp ? parseFloat(orderTp) : null,
                });
              }
            }}
            className="w-full py-2 bg-[#26a69a] hover:bg-[#1e8880] rounded text-sm mb-2"
          >
            + BUY
          </button>
          <button 
            onClick={() => {
              const amt = parseFloat(orderAmount) || 0.001;
              if (currentCandle) {
                openPosition({
                  symbol: pair,
                  side: 'sell',
                  amount: amt,
                  entry_price: currentCandle.close,
                  opened_at: new Date().toISOString(),
                  stop_loss: orderSl ? parseFloat(orderSl) : null,
                  take_profit: orderTp ? parseFloat(orderTp) : null,
                });
              }
            }}
            className="w-full py-2 bg-[#ef5350] hover:bg-[#d32f2f] rounded text-sm"
          >
            + SELL
          </button>
          <div className="flex flex-col gap-2 mt-2">
            <input
              type="number"
              value={orderAmount}
              onChange={(e) => setOrderAmount(e.target.value)}
              placeholder="Lots"
              step="0.001"
              min="0.001"
              className="w-full px-2 py-1 bg-[#131722] rounded text-sm outline-none focus:ring-1 focus:ring-[#2962ff]"
            />
            <input
              type="number"
              value={orderTp}
              onChange={(e) => setOrderTp(e.target.value)}
              placeholder="TP"
              className="w-full px-2 py-1 bg-[#131722] rounded text-sm outline-none focus:ring-1 focus:ring-[#2962ff]"
            />
            <input
              type="number"
              value={orderSl}
              onChange={(e) => setOrderSl(e.target.value)}
              placeholder="SL"
              className="w-full px-2 py-1 bg-[#131722] rounded text-sm outline-none focus:ring-1 focus:ring-[#2962ff]"
            />
          </div>
        </div>

        {/* Account */}
        <div className="p-3 flex-1">
          <h3 className="text-xs text-gray-400 uppercase mb-2">Account</h3>
          <div className="bg-[#131722] rounded px-3 py-2 mb-2">
            <span className="text-lg font-semibold text-[#2962ff]">{pair}</span>
          </div>
          <div className="space-y-2">
            <div className="flex justify-between items-center text-sm">
              <span className="text-gray-400">Balance:</span>
              {isEditingBalance ? (
                <div className="flex items-center gap-1">
                  <input
                    type="number"
                    value={balanceInput}
                    onChange={(e) => setBalanceInput(e.target.value)}
                    className="w-20 px-1 py-0.5 bg-[#131722] rounded text-xs outline-none focus:ring-1 focus:ring-[#2962ff]"
                  />
                  <button
                    onClick={() => {
                      const newBalance = parseFloat(balanceInput) || 10000;
                      setInitialBalance(newBalance);
                      setIsEditingBalance(false);
                    }}
                    className="text-[#26a69a] hover:text-[#1e8880] text-xs"
                  >
                    ✓
                  </button>
                  <button
                    onClick={() => {
                      setBalanceInput(initialBalance.toString());
                      setIsEditingBalance(false);
                    }}
                    className="text-gray-400 hover:text-white text-xs"
                  >
                    ✕
                  </button>
                </div>
              ) : (
                <span 
                  className="cursor-pointer hover:text-[#2962ff]"
                  onClick={() => setIsEditingBalance(true)}
                >
                  {balance.toFixed(2)} USDT
                </span>
              )}
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-gray-400">Unrealized:</span>
              <span className={computedUnrealized >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                {computedUnrealized >= 0 ? '+' : ''}{computedUnrealized.toFixed(2)} USDT
              </span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-gray-400">Realized:</span>
              <span className={totalRealized >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                {totalRealized >= 0 ? '+' : ''}{totalRealized.toFixed(2)} USDT
              </span>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 flex flex-col overflow-hidden">
        {children}
      </main>
    </div>
  );
}