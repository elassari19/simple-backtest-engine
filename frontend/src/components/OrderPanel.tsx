'use client';

import { useState, useCallback, useEffect, useRef } from 'react';
import { useReplayStore, Position } from '@/stores/replayStore';

interface OrderPanelProps {
  height?: number;
}

type TabType = 'open' | 'closed';

export function OrderPanel({ height = 280 }: OrderPanelProps) {
  const [activeTab, setActiveTab] = useState<TabType>('open');
  const [panelHeight, setPanelHeight] = useState(height);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [quickTp, setQuickTp] = useState('');
  const [quickSl, setQuickSl] = useState('');
  const resizeRef = useRef<HTMLDivElement>(null);

const {
    positions,
    openPosition,
    closePosition,
    updatePositionTP,
    updatePositionSL,
    pair,
    currentIndex,
    candles,
    createOrder,
    setFocusedCandle,
    timeframe,
  } = useReplayStore();

  const openPositions = positions.filter(p => !p.closed_at);
  const closedPositions = positions.filter(p => p.closed_at);

  const TIMEFRAME_MULTIPLIER = { '1m': 1, '5m': 5, '15m': 15, '30m': 30, '1h': 60, '4h': 240, '1d': 1440 }[timeframe] || 1;
  const candleIndex = currentIndex * TIMEFRAME_MULTIPLIER;
  const currentCandle = candles[candleIndex] || null;

  const handleResizeStart = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    setIsDragging(true);
  }, []);

  useEffect(() => {
    if (!isDragging) return;

    const handleMouseMove = (e: MouseEvent) => {
      const newHeight = window.innerHeight - e.clientY - 50;
      setPanelHeight(Math.max(150, Math.min(500, newHeight)));
    };

    const handleMouseUp = () => {
      setIsDragging(false);
    };

    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);

    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
    };
  }, [isDragging]);

  const handleQuickTrade = (side: 'buy' | 'sell', amount: number) => {
    if (!currentCandle) return;
    openPosition({
      symbol: pair,
      side,
      amount,
      entry_price: currentCandle.close,
      opened_at: new Date().toISOString(),
      stop_loss: quickSl ? parseFloat(quickSl) : null,
      take_profit: quickTp ? parseFloat(quickTp) : null,
    });
  };

  const formatTime = (iso: string) => {
    const date = new Date(iso);
    return date.toLocaleString();
  };

  const formatDuration = (start: string, end: string | null) => {
    if (!end) return '-';
    const startD = new Date(start).getTime();
    const endD = new Date(end).getTime();
    const mins = Math.floor((endD - startD) / 60000);
    if (mins < 60) return `${mins}m`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours}h ${mins % 60}m`;
    const days = Math.floor(hours / 24);
    return `${days}d ${hours % 24}h`;
  };

  if (isCollapsed) {
    return (
      <div 
        className="bg-[#1e222d] border-t border-[#2a2e39] flex items-center justify-between px-4"
        style={{ height: 40 }}
      >
        <div className="flex items-center gap-4">
          <button
            onClick={() => setActiveTab('open')}
            className={`text-sm ${activeTab === 'open' ? 'text-white' : 'text-gray-400'}`}
          >
            Open ({openPositions.length})
          </button>
          <button
            onClick={() => setActiveTab('closed')}
            className={`text-sm ${activeTab === 'closed' ? 'text-white' : 'text-gray-400'}`}
          >
            Closed ({closedPositions.length})
          </button>
        </div>
        <button
          onClick={() => setIsCollapsed(false)}
          className="text-gray-400 hover:text-white"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 15l7-7 7 7" />
          </svg>
        </button>
      </div>
    );
  }

  return (
    <div 
      className="bg-[#1e222d] border-t border-[#2a2e39] flex flex-col"
      style={{ height: panelHeight }}
    >
      {/* Resize Handle */}
      <div
        ref={resizeRef}
        onMouseDown={handleResizeStart}
        className="h-1 bg-[#2a2e39] hover:bg-[#2962ff] cursor-ns-resize transition-colors"
      />

      {/* Header */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-[#2a2e39]">
        <div className="flex items-center gap-4">
          <button
            onClick={() => setActiveTab('open')}
            className={`text-sm pb-2 border-b-2 ${
              activeTab === 'open' 
                ? 'text-white border-[#2962ff]' 
                : 'text-gray-400 border-transparent hover:text-white'
            }`}
          >
            Open Orders ({openPositions.length})
          </button>
          <button
            onClick={() => setActiveTab('closed')}
            className={`text-sm pb-2 border-b-2 ${
              activeTab === 'closed' 
                ? 'text-white border-[#2962ff]' 
                : 'text-gray-400 border-transparent hover:text-white'
            }`}
          >
            Closed ({closedPositions.length})
          </button>
        </div>
        <button
          onClick={() => setIsCollapsed(true)}
          className="text-gray-400 hover:text-white"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
          </svg>
        </button>
      </div>

      {/* Table */}
      <div className="flex-1 overflow-auto">
        {activeTab === 'open' ? (
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-[#1e222d]">
              <tr className="text-left text-gray-400 text-xs">
                <th className="px-3 py-2">ID</th>
                <th className="px-3 py-2">Side</th>
                <th className="px-3 py-2">Lot</th>
                <th className="px-3 py-2">Open</th>
                <th className="px-3 py-2">Current</th>
                <th className="px-3 py-2">TP</th>
                <th className="px-3 py-2">SL</th>
                <th className="px-3 py-2">P&L</th>
                <th className="px-3 py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {openPositions.length === 0 ? (
                <tr>
                  <td colSpan={9} className="text-center text-gray-400 py-8">
                    No open positions
                  </td>
                </tr>
              ) : (
                openPositions.map((pos) => {
                  const currentPrice = currentCandle?.close ?? 0;
                  const priceDiff = pos.side === 'buy'
                    ? currentPrice - pos.entry_price
                    : pos.entry_price - currentPrice;
                  const LOT_SIZE = 100000;
                  const pnl = priceDiff * pos.amount * LOT_SIZE;
                  
                  return (
                    <tr key={pos.id} className="border-t border-[#2a2e39] hover:bg-[#2a2e39]/50">
                      <td className="px-3 py-2 font-mono text-xs text-gray-400">
                        {pos.id.slice(0, 8)}
                      </td>
                      <td className="px-3 py-2">
                        <span className={pos.side === 'buy' ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                          {pos.side.toUpperCase()}
                        </span>
                      </td>
                      <td className="px-3 py-2">{pos.amount}</td>
                      <td className="px-3 py-2">{pos.entry_price.toFixed(2)}</td>
                      <td className="px-3 py-2">{currentCandle?.close.toFixed(2)}</td>
                      <td className="px-3 py-2 text-[#26a69a]">
                        {pos.take_profit ? pos.take_profit.toFixed(2) : '-'}
                      </td>
                      <td className="px-3 py-2 text-[#ef5350]">
                        {pos.stop_loss ? pos.stop_loss.toFixed(2) : '-'}
                      </td>
                      <td className={`px-3 py-2 ${pnl >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}`}>
                        {pnl >= 0 ? '+' : ''}{pnl.toFixed(2)}
                      </td>
                      <td className="px-3 py-2">
                        <button
                          onClick={() => closePosition(pos.id, currentCandle?.close || 0)}
                          className="text-xs px-2 py-1 bg-[#ef5350]/20 text-[#ef5350] rounded hover:bg-[#ef5350]/30"
                        >
                          Close
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        ) : (
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-[#1e222d]">
              <tr className="text-left text-gray-400 text-xs">
                <th className="px-3 py-2">ID</th>
                <th className="px-3 py-2">Side</th>
                <th className="px-3 py-2">Lot</th>
                <th className="px-3 py-2">Open Price</th>
                <th className="px-3 py-2">Close Price</th>
                <th className="px-3 py-2">TP</th>
                <th className="px-3 py-2">SL</th>
                <th className="px-3 py-2">P&L</th>
                <th className="px-3 py-2">Duration</th>
              </tr>
            </thead>
            <tbody>
              {closedPositions.length === 0 ? (
                <tr>
                  <td colSpan={9} className="text-center text-gray-400 py-8">
                    No closed positions
                  </td>
                </tr>
              ) : (
                closedPositions.map((pos) => (
                  <tr key={pos.id} className="border-t border-[#2a2e39] hover:bg-[#2a2e39]/50">
                    <td className="px-3 py-2 font-mono text-xs text-gray-400">
                      {pos.id.slice(0, 8)}
                    </td>
                    <td className="px-3 py-2">
                      <span className={pos.side === 'buy' ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                        {pos.side.toUpperCase()}
                      </span>
                    </td>
                    <td className="px-3 py-2">{pos.amount}</td>
                    <td className="px-3 py-2">{pos.entry_price.toFixed(2)}</td>
                    <td className="px-3 py-2">
                      {(() => {
                        const closePrice = pos.side === 'buy'
                          ? pos.entry_price + (pos.realized_pnl / pos.amount)
                          : pos.entry_price - (pos.realized_pnl / pos.amount);
                        return closePrice.toFixed(2);
                      })()}
                    </td>
                    <td className="px-3 py-2 text-[#26a69a]">
                      {pos.take_profit ? pos.take_profit.toFixed(2) : '-'}
                    </td>
                    <td className="px-3 py-2 text-[#ef5350]">
                      {pos.stop_loss ? pos.stop_loss.toFixed(2) : '-'}
                    </td>
                    <td className={`px-3 py-2 ${pos.realized_pnl >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}`}>
                      {pos.realized_pnl >= 0 ? '+' : ''}{pos.realized_pnl.toFixed(2)}
                    </td>
                    <td className="px-3 py-2 text-gray-400">
                      {formatDuration(pos.opened_at, pos.closed_at)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        )}
      </div>

      {/* Quick Trade */}
      {activeTab === 'open' && currentCandle && (
        <div className="p-3 border-t border-[#2a2e39]">
          <div className="flex items-center gap-2 mb-2">
            <input
              type="number"
              id="quickAmount"
              placeholder="Lots"
              className="w-20 px-2 py-1 bg-[#131722] rounded text-sm outline-none focus:ring-1 focus:ring-[#2962ff]"
              step="0.001"
              min="0.001"
            />
            <input
              type="number"
              value={quickTp}
              onChange={(e) => setQuickTp(e.target.value)}
              placeholder="TP"
              className="w-20 px-2 py-1 bg-[#131722] rounded text-sm outline-none focus:ring-1 focus:ring-[#2962ff]"
            />
            <input
              type="number"
              value={quickSl}
              onChange={(e) => setQuickSl(e.target.value)}
              placeholder="SL"
              className="w-20 px-2 py-1 bg-[#131722] rounded text-sm outline-none focus:ring-1 focus:ring-[#2962ff]"
            />
            <button
              onClick={() => {
                const input = document.getElementById('quickAmount') as HTMLInputElement;
                const amt = parseFloat(input.value) || 0.001;
                handleQuickTrade('buy', amt);
              }}
              className="flex-1 py-1 bg-[#26a69a] hover:bg-[#1e8880] rounded text-sm"
            >
              BUY
            </button>
            <button
              onClick={() => {
                const input = document.getElementById('quickAmount') as HTMLInputElement;
                const amt = parseFloat(input.value) || 0.001;
                handleQuickTrade('sell', amt);
              }}
              className="flex-1 py-1 bg-[#ef5350] hover:bg-[#d32f2f] rounded text-sm"
            >
              SELL
            </button>
          </div>
        </div>
      )}
    </div>
  );
}