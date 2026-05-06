'use client';

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { Chart } from '@/components/Chart';
import { useReplayStore } from '@/stores/replayStore';
import { useMarketsStore } from '@/stores/marketsStore';

const TIMEFRAMES = ['1m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1D', '1W', '1M'];

export default function Home() {
  const router = useRouter();
  const [selectedPair, setSelectedPair] = useState('BTCUSDT');
  const [selectedTimeframe, setSelectedTimeframe] = useState('1h');
  const [isSymbolPickerOpen, setIsSymbolPickerOpen] = useState(false);
  const [isTimeframePickerOpen, setIsTimeframePickerOpen] = useState(false);
  const [symbolSearch, setSymbolSearch] = useState('');
  
  const { fetchChartData, isLoading, error, candles, lastCandle, focusedCandle, setPair, setTimeframe } = useReplayStore();
  const { exchanges, symbols, selectedExchange, fetchExchanges, setSelectedExchange } = useMarketsStore();

  useEffect(() => {
    fetchExchanges();
  }, [fetchExchanges]);

  useEffect(() => {
    setPair(selectedPair);
    setTimeframe(selectedTimeframe);
    fetchChartData(selectedPair, selectedTimeframe);
  }, [selectedPair, selectedTimeframe, fetchChartData, setPair, setTimeframe]);

  const handleSymbolSelect = (symbol: string) => {
    setSelectedPair(symbol.replace('/', ''));
    setIsSymbolPickerOpen(false);
  };

  const handleGoToReplay = () => {
    router.push('/replay');
  };

  return (
    <div className="flex flex-col h-screen bg-[#131722] text-white">
      <header className="flex items-center justify-between px-3 py-2 bg-[#1e222d] border-b border-[#2a2e39]">
        <div className="flex items-center gap-4">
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
                    <span className="text-gray-400">O: {display.open.toFixed(2)}</span>
                    <span className="text-gray-400">H: {display.high.toFixed(2)}</span>
                    <span className="text-gray-400">L: {display.low.toFixed(2)}</span>
                  </>
                );
              })()}
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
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

          <button 
            onClick={handleGoToReplay}
            className="p-2 hover:bg-[#2a2e39] rounded transition-colors text-[#2962ff]" 
            title="Go to Replay"
          >
            <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
              <path d="M8 5v14l11-7z"/>
            </svg>
          </button>
          
          <button className="p-2 hover:bg-[#2a2e39] rounded transition-colors" title="Fullscreen">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4" />
            </svg>
          </button>
        </div>
      </header>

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