import { create } from 'zustand';

const CURRENT_YEAR = new Date().getFullYear();
const DEFAULT_START_DATE = `${CURRENT_YEAR}-01-01`;
const DEFAULT_END_DATE = `${CURRENT_YEAR}-12-31`;

export interface CandleData {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

interface ReplayState {
  candles: CandleData[];
  lastCandle: CandleData | null;
  focusedCandle: CandleData | null;
  balance: number;
  unrealizedPnl: number;
  isLoading: boolean;
  error: string | null;
  pair: string;
  timeframe: string;
  sessionId: string | null;
  status: 'idle' | 'playing' | 'paused' | 'stopped';
  
  setCandles: (candles: CandleData[]) => void;
  setLastCandle: (candle: CandleData | null) => void;
  setFocusedCandle: (candle: CandleData | null) => void;
  setBalance: (balance: number) => void;
  setUnrealizedPnl: (pnl: number) => void;
  appendCandles: (newCandles: CandleData[]) => void;
  fetchChartData: (pair: string, timeframe: string, startDate?: string, endDate?: string) => Promise<void>;
  setPair: (pair: string) => void;
  setTimeframe: (timeframe: string) => void;
  clearError: () => void;
  startSession: () => Promise<void>;
  pauseSession: () => Promise<void>;
  resumeSession: () => Promise<void>;
  stopSession: () => Promise<void>;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export const useReplayStore = create<ReplayState>((set, get) => ({
  candles: [],
  lastCandle: null,
  focusedCandle: null,
  balance: 10000,
  unrealizedPnl: 0,
  isLoading: false,
  error: null,
  pair: 'BTCUSDT',
  timeframe: '1h',
  sessionId: null,
  status: 'idle',

  setCandles: (candles) => set({ candles }),
  
setLastCandle: (candle) => set({ lastCandle: candle }),
  
  setFocusedCandle: (candle) => set({ focusedCandle: candle }),
  
  setBalance: (balance) => set({ balance }),
  
  setUnrealizedPnl: (pnl) => set({ unrealizedPnl: pnl }),
  
  appendCandles: (newCandles) => {
    const { candles } = get();
    set({ candles: [...candles, ...newCandles] });
  },

  setPair: (pair) => set({ pair }),
  
  setTimeframe: (timeframe) => set({ timeframe }),

  clearError: () => set({ error: null }),

  fetchChartData: async (pair, timeframe, startDate = DEFAULT_START_DATE, endDate = DEFAULT_END_DATE) => {
    set({ isLoading: true, error: null });
    try {
      const response = await fetch(
        `${API_BASE}/replay/chart/${pair}?timeframe=${timeframe}&start_date=${startDate}&end_date=${endDate}`
      );
      
      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.detail || `Failed to fetch chart data (${response.status})`);
      }
      
      const data = await response.json();
      
      if (!data.candles || data.candles.length === 0) {
        throw new Error('No chart data found for the selected parameters');
      }
      
      set({ 
        candles: data.candles, 
        lastCandle: data.candles[data.candles.length - 1],
        pair,
        timeframe,
        isLoading: false 
      });
    } catch (error) {
      console.error('[ReplayStore] Fetch error:', error);
      set({ 
        error: error instanceof Error ? error.message : 'Unknown error',
        isLoading: false 
      });
    }
  },

  startSession: async () => {
    const { pair, timeframe } = get();
    set({ isLoading: true, error: null });
    try {
      const response = await fetch(
        `${API_BASE}/replay/session/start?symbol=${pair}&timeframe=${timeframe}`,
        { method: 'POST' }
      );
      
      if (!response.ok) throw new Error('Failed to start session');
      
      const data = await response.json();
      set({ sessionId: data.session_id, status: 'playing', isLoading: false });
    } catch (error) {
      set({ 
        error: error instanceof Error ? error.message : 'Failed to start session',
        isLoading: false 
      });
    }
  },

  pauseSession: async () => {
    const { sessionId } = get();
    if (!sessionId) return;
    
    try {
      await fetch(`${API_BASE}/replay/session/${sessionId}/pause`, { method: 'POST' });
      set({ status: 'paused' });
    } catch (error) {
      console.error('Failed to pause session:', error);
    }
  },

  resumeSession: async () => {
    const { sessionId } = get();
    if (!sessionId) return;
    
    try {
      await fetch(`${API_BASE}/replay/session/${sessionId}/resume`, { method: 'POST' });
      set({ status: 'playing' });
    } catch (error) {
      console.error('Failed to resume session:', error);
    }
  },

  stopSession: async () => {
    const { sessionId } = get();
    if (!sessionId) return;
    
    try {
      await fetch(`${API_BASE}/replay/session/${sessionId}/stop`, { method: 'POST' });
      set({ sessionId: null, status: 'stopped' });
    } catch (error) {
      console.error('Failed to stop session:', error);
    }
  },
}));