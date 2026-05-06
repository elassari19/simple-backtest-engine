'use client';

import { useState, useEffect } from 'react';
import { Chart } from '@/components/Chart';
import { useReplayStore } from '@/stores/replayStore';
import { useMarketsStore } from '@/stores/marketsStore';

const TIMEFRAMES = ['1m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1D', '1W', '1M'];

export default function Home() {
  const [selectedPair, setSelectedPair] = useState('BTCUSDT');
  const [selectedTimeframe, setSelectedTimeframe] = useState('1h');
  const [isSymbolPickerOpen, setIsSymbolPickerOpen] = useState(false);
  const [isTimeframePickerOpen, setIsTimeframePickerOpen] = useState(false);
  const [symbolSearch, setSymbolSearch] = useState('');
  
  const { fetchChartData, isLoading, error, candles, lastCandle, focusedCandle } = useReplayStore();
  const { exchanges, symbols, selectedExchange, fetchExchanges, fetchSymbols, setSelectedExchange } = useMarketsStore();

  useEffect(() => {
    fetchExchanges();
  }, [fetchExchanges]);

  useEffect(() => {
    fetchChartData(selectedPair, selectedTimeframe);
  }, [selectedPair, selectedTimeframe, fetchChartData]);

  const handleSymbolSelect = (symbol: string) => {
    setSelectedPair(symbol.replace('/', ''));
    setIsSymbolPickerOpen(false);
  };

  return (
    <div className="flex flex-col h-screen bg-[#131722] text-white">
      {/* Header */}
      <header className="flex items-center justify-between px-3 py-2 bg-[#1e222d] border-b border-[#2a2e39]">
        {/* Left Nav */}
        <div className="flex items-center gap-4">
          {/* Symbol Picker */}
          <div className="relative">
            <button
              onClick={() => setIsSymbolPickerOpen(!isSymbolPickerOpen)}
              className="flex items-center gap-2 px-3 py-1.5 rounded hover:bg-[#2a2e39] transition-colors"
            >
              <span className="text-lg font-semibold">{selectedPair}</span>
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </button>
            
            {isSymbolPickerOpen && (
              <div className="absolute top-full left-0 mt-1 w-80 bg-[#1e222d] border border-[#2a2e39] rounded-lg shadow-xl z-50">
                <div className="p-2 border-b border-[#2a2e39]">
                  <input
                    type="text"
                    placeholder="Search symbol..."
                    value={symbolSearch}
                    onChange={(e) => setSymbolSearch(e.target.value)}
                    className="w-full px-3 py-2 bg-[#2a2e39] rounded text-sm outline-none focus:ring-1 focus:ring-[#2962ff]"
                  />
                </div>
                <div className="max-h-64 overflow-y-auto">
                  {symbols.slice(0, 50).map((s) => (
                    <button
                      key={s.symbol}
                      onClick={() => handleSymbolSelect(s.symbol)}
                      className="w-full px-4 py-2 text-left hover:bg-[#2a2e39] flex items-center justify-between"
                    >
                      <span className="font-medium">{s.symbol}</span>
                      {s.price && <span className="text-gray-400 text-sm">{s.price.toFixed(2)}</span>}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Exchange Selector */}
          <div className="relative">
            <select
              value={selectedExchange}
              onChange={(e) => setSelectedExchange(e.target.value)}
              className="bg-transparent border border-[#2a2e39] rounded px-2 py-1 text-sm cursor-pointer hover:bg-[#2a2e39]"
            >
              {exchanges.map((ex) => (
                <option key={ex.id} value={ex.id}>{ex.name}</option>
              ))}
            </select>
          </div>

          {/* Price Display */}
          {candles.length > 0 && (
            <div className="flex items-center gap-3 text-sm">
              {(() => {
                const display = focusedCandle || lastCandle;
                if (!display) return null;
                return (
                  <>
                    <span className={`font-semibold ${focusedCandle ? 'text-[#2962ff]' : 'text-[#26a69a]'}`}>
                      {display.close.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    </span>
                    <span className="text-gray-400">
                      O: {display.open.toFixed(2)}
                    </span>
                    <span className="text-gray-400">
                      H: {display.high.toFixed(2)}
                    </span>
                    <span className="text-gray-400">
                      L: {display.low.toFixed(2)}
                    </span>
                  </>
                );
              })()}
            </div>
          )}
        </div>

        {/* Right Nav */}
        <div className="flex items-center gap-2">
          {/* Timeframe Dropdown */}
          <div className="relative">
            <button
              onClick={() => setIsTimeframePickerOpen(!isTimeframePickerOpen)}
              className="flex items-center gap-2 px-3 py-1.5 bg-[#2a2e39] rounded hover:bg-[#3a3f4b] transition-colors"
            >
              <span className="text-sm font-medium">{selectedTimeframe}</span>
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </button>
            
            {isTimeframePickerOpen && (
              <div className="absolute top-full right-0 mt-1 w-24 bg-[#1e222d] border border-[#2a2e39] rounded-lg shadow-xl z-50">
                {TIMEFRAMES.map((tf) => (
                  <button
                    key={tf}
                    onClick={() => {
                      setSelectedTimeframe(tf);
                      setIsTimeframePickerOpen(false);
                    }}
                    className={`w-full px-4 py-2 text-sm text-left transition-colors ${
                      selectedTimeframe === tf
                        ? 'bg-[#2962ff] text-white'
                        : 'hover:bg-[#2a2e39] text-gray-300'
                    }`}
                  >
                    {tf}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Actions */}
          <button className="p-2 hover:bg-[#2a2e39] rounded transition-colors" title="Indicators">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M7 12l3-3 3 3 4-4M8 21l4-4 4 4M3 4h18M4 4h16v12a1 1 0 01-1 1H5a1 1 0 01-1-1V4z" />
            </svg>
          </button>
          <button className="p-2 hover:bg-[#2a2e39] rounded transition-colors" title="Fullscreen">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4" />
            </svg>
          </button>
          <button className="p-2 hover:bg-[#2a2e39] rounded transition-colors" title="Settings">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
            </svg>
          </button>
        </div>
      </header>

      {/* Chart Area */}
      <main className="flex-1 relative">
        {isLoading && (
          <div className="absolute inset-0 flex items-center justify-center bg-[#131722]/50 z-10">
            <div className="flex items-center gap-2 text-gray-400">
              <svg className="w-5 h-5 animate-spin" fill="none" viewBox="0 0 24 24">
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
              </svg>
              Loading...
            </div>
          </div>
        )}
        {error && (
          <div className="absolute top-4 left-1/2 -translate-x-1/2 bg-red-500/20 text-red-400 px-4 py-2 rounded z-10">
            {error}
          </div>
        )}
        <Chart pair={selectedPair} timeframe={selectedTimeframe} height={600} />
      </main>
    </div>
  );
}