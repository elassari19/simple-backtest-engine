import { create } from 'zustand';
import { persist } from 'zustand/middleware';

const CURRENT_YEAR = new Date().getFullYear();
const DEFAULT_START_DATE = `${CURRENT_YEAR}-01-01`;
const DEFAULT_END_DATE = `${CURRENT_YEAR}-12-31`;

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface CandleData {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export type OrderType = 'market' | 'limit' | 'stop' | 'stop_limit';
export type OrderSide = 'buy' | 'sell';
export type OrderStatus = 'pending' | 'filled' | 'partial' | 'cancelled' | 'rejected';

export interface Order {
  id: string;
  symbol: string;
  order_type: OrderType;
  side: OrderSide;
  amount: number;
  price: number | null;
  stop_price: number | null;
  status: OrderStatus;
  filled_amount: number;
  filled_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  created_at: string;
  updated_at: string | null;
}

export interface Position {
  id: string;
  symbol: string;
  side: OrderSide;
  amount: number;
  entry_price: number;
  unrealized_pnl: number;
  realized_pnl: number;
  opened_at: string;
  closed_at: string | null;
  closed_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  orders: string[];
}

interface ReplayState {
  candles: CandleData[];
  lastCandle: CandleData | null;
  focusedCandle: CandleData | null;
  displayedCandle: CandleData | null;
  pair: string;
  timeframe: string;
  
  replayMode: boolean;
  currentIndex: number;
  playbackSpeed: number;
  status: 'idle' | 'playing' | 'paused' | 'stopped';
  
  balance: number;
  initialBalance: number;
  unrealizedPnl: number;
  realizedPnl: number;
  
  orders: Order[];
  positions: Position[];
  sessionId: string | null;
  
  isLoading: boolean;
  error: string | null;
  
  fetchChartData: (pair: string, timeframe: string, startDate?: string, endDate?: string) => Promise<void>;
  setPair: (pair: string) => void;
  setTimeframe: (timeframe: string) => void;
  setFocusedCandle: (candle: CandleData | null) => void;
  clearError: () => void;
  
  setReplayMode: (active: boolean) => void;
  setCurrentIndex: (index: number) => void;
  setPlaybackSpeed: (speed: number) => void;
  stepForward: () => void;
  stepBackward: () => void;
  togglePlayback: () => void;
  goToStart: () => void;
  goToEnd: () => void;
  
  createOrder: (order: Omit<Order, 'id' | 'created_at' | 'updated_at' | 'filled_amount' | 'filled_price' | 'status'>) => Order;
  cancelOrder: (orderId: string) => void;
  processOrder: (orderId: string, candle: CandleData) => void;
  
  openPosition: (position: Omit<Position, 'id' | 'unrealized_pnl' | 'realized_pnl' | 'closed_at' | 'orders'>) => Position;
  closePosition: (positionId: string, price: number) => void;
  updatePositionTP: (positionId: string, takeProfit: number | null) => void;
  updatePositionSL: (positionId: string, stopLoss: number | null) => void;
  
  checkOrdersAndPositions: (candle: CandleData) => void;
  calculatePnL: () => { unrealized: number; realized: number };
  getVisibleCandles: () => CandleData[];
  getCurrentCandle: () => CandleData | null;
  setDisplayedCandle: () => void;
  setInitialBalance: (balance: number) => void;
  resetBalance: () => void;
}

export const useReplayStore = create<ReplayState>()(
  persist(
    (set, get) => ({
      candles: [],
      lastCandle: null,
      focusedCandle: null,
      displayedCandle: null,
      pair: 'BTCUSDT',
      timeframe: '1h',
      
      replayMode: false,
      currentIndex: 0,
      playbackSpeed: 1,
      status: 'idle',
      
      balance: 10000,
      initialBalance: 10000,
      unrealizedPnl: 0,
      realizedPnl: 0,
      
      orders: [],
      positions: [],
      sessionId: null,
      
      isLoading: false,
      error: null,

      fetchChartData: async (pair, timeframe, startDate = DEFAULT_START_DATE, endDate = DEFAULT_END_DATE) => {
        set({ isLoading: true, error: null, pair, timeframe });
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
          
          const candles = data.candles;
          set({ 
            candles, 
            lastCandle: candles[candles.length - 1],
            currentIndex: candles.length - 1,
            isLoading: false,
            initialBalance: get().initialBalance || 10000,
          });
        } catch (error) {
          console.error('[ReplayStore] Fetch error:', error);
          set({ 
            error: error instanceof Error ? error.message : 'Unknown error',
            isLoading: false 
          });
        }
      },

      setPair: (pair) => set({ pair }),
      
      setTimeframe: (timeframe) => set({ timeframe }),

      setFocusedCandle: (candle) => set({ focusedCandle: candle }),
      
      clearError: () => set({ error: null }),

      setInitialBalance: (balance) => set({ 
        initialBalance: balance,
        balance: balance,
        unrealizedPnl: 0,
        realizedPnl: 0,
        positions: [],
        orders: [],
      }),

      resetBalance: () => {
        const { initialBalance } = get();
        set({ 
          balance: initialBalance,
          unrealizedPnl: 0,
          realizedPnl: 0,
          positions: [],
          orders: [],
        });
      },

      setReplayMode: (active) => {
        if (active) {
          const { candles, currentIndex } = get();
          set({ 
            replayMode: true, 
            currentIndex: Math.min(currentIndex, candles.length - 1),
            status: 'paused',
          });
        } else {
          set({ replayMode: false, status: 'idle' });
        }
      },

      setCurrentIndex: (index) => {
        const { candles } = get();
        const newIndex = Math.max(0, Math.min(index, candles.length - 1));
        const visibleCandles = candles.slice(0, newIndex + 1);
        const currentCandle = candles[newIndex];
        
        let unrealizedPnl = 0;
        const positions = get().positions.filter(p => !p.closed_at);
        
        for (const pos of positions) {
          if (pos.side === 'buy') {
            unrealizedPnl += (currentCandle.close - pos.entry_price) * pos.amount;
          } else {
            unrealizedPnl += (pos.entry_price - currentCandle.close) * pos.amount;
          }
        }
        
        set({ 
          currentIndex: newIndex,
          unrealizedPnl,
          focusedCandle: currentCandle,
        });
        
        get().setDisplayedCandle();
      },

      setPlaybackSpeed: (speed) => set({ playbackSpeed: speed }),

      setDisplayedCandle: () => {
        const { candles, currentIndex, timeframe } = get();
        if (candles.length === 0) return;
        
        const minutes = { '1m': 1, '5m': 5, '15m': 15, '30m': 30, '1h': 60, '4h': 240, '1d': 1440 }[timeframe] || 60;
        const visibleCandles = candles.slice(0, currentIndex + 1);
        
        const uniqueMap = new Map<string, CandleData>();
        for (const c of visibleCandles) {
          uniqueMap.set(c.time, c);
        }
        const sortedRaw = [...uniqueMap.values()].sort((a, b) => new Date(a.time).getTime() - new Date(b.time).getTime());
        
        if (minutes <= 1) {
          const displayed = sortedRaw[sortedRaw.length - 1] || null;
          set({ displayedCandle: displayed });
          return;
        }
        
        const bucketMap = new Map<string, CandleData>();
        for (const c of sortedRaw) {
          if (!c.time) continue;
          const candleTime = new Date(c.time).getTime();
          const bucketTimeMs = Math.floor(candleTime / (minutes * 60000)) * (minutes * 60000);
          const bucketTime = new Date(bucketTimeMs).toISOString();
          
          const existing = bucketMap.get(bucketTime);
          if (existing) {
            existing.high = Math.max(existing.high, c.high);
            existing.low = Math.min(existing.low, c.low);
            existing.close = c.close;
            existing.volume += c.volume;
          } else {
            bucketMap.set(bucketTime, { ...c, time: bucketTime });
          }
        }
        
        const sorted = [...bucketMap.values()].sort((a, b) => new Date(a.time).getTime() - new Date(b.time).getTime());
        const displayed = sorted[sorted.length - 1] || null;
        set({ displayedCandle: displayed });
      },

      stepForward: () => {
        const { currentIndex, candles, playbackSpeed, status, replayMode } = get();
        if (!replayMode || status !== 'playing') return;
        
        const step = Math.max(1, Math.floor(playbackSpeed));
        const newIndex = Math.min(currentIndex + step, candles.length - 1);
        get().setCurrentIndex(newIndex);
        
        const currentCandle = candles[newIndex];
        get().checkOrdersAndPositions(currentCandle);
        
        if (newIndex >= candles.length - 1) {
          set({ status: 'stopped' });
        }
      },

      stepBackward: () => {
        const { currentIndex } = get();
        const step = Math.max(1, Math.floor(get().playbackSpeed));
        get().setCurrentIndex(Math.max(0, currentIndex - step));
      },

      togglePlayback: () => {
        const { status, replayMode, candles, currentIndex } = get();
        if (!replayMode) return;
        
        if (status === 'playing') {
          set({ status: 'paused' });
        } else if (status === 'paused' || status === 'idle') {
          if (currentIndex >= candles.length - 1) {
            get().setCurrentIndex(0);
          }
          set({ status: 'playing' });
        } else {
          set({ status: 'playing' });
        }
      },

      goToStart: () => {
        get().setCurrentIndex(0);
      },

      goToEnd: () => {
        const { candles } = get();
        get().setCurrentIndex(candles.length - 1);
      },

      createOrder: (orderData) => {
        const order: Order = {
          ...orderData,
          id: crypto.randomUUID(),
          created_at: new Date().toISOString(),
          updated_at: null,
          filled_amount: 0,
          filled_price: null,
          status: 'pending',
        };
        set((state) => ({ orders: [...state.orders, order] }));
        return order;
      },

      cancelOrder: (orderId) => {
        set((state) => ({
          orders: state.orders.map(o => 
            o.id === orderId ? { ...o, status: 'cancelled', updated_at: new Date().toISOString() } : o
          ),
        }));
      },

      processOrder: (orderId, candle) => {
        const state = get();
        const order = state.orders.find(o => o.id === orderId);
        if (!order || order.status !== 'pending') return;

        let shouldFill = false;
        let fillPrice = candle.close;

        if (order.order_type === 'market') {
          shouldFill = true;
        } else if (order.order_type === 'limit' && order.price) {
          if (order.side === 'buy' && candle.low <= order.price) shouldFill = true;
          else if (order.side === 'sell' && candle.high >= order.price) shouldFill = true;
        } else if (order.order_type === 'stop' && order.stop_price) {
          if (order.side === 'buy' && candle.high >= order.stop_price) shouldFill = true;
          else if (order.side === 'sell' && candle.low <= order.stop_price) shouldFill = true;
        }

        if (shouldFill) {
          const position = get().openPosition({
            symbol: order.symbol,
            side: order.side,
            amount: order.amount,
            entry_price: fillPrice,
            opened_at: new Date().toISOString(),
            stop_loss: order.stop_loss,
            take_profit: order.take_profit,
          });

          set((state) => ({
            orders: state.orders.map(o => 
              o.id === orderId ? { 
                ...o, 
                status: 'filled', 
                filled_amount: order.amount,
                filled_price: fillPrice,
                updated_at: new Date().toISOString(),
              } : o
            ),
          }));
        }
      },

      checkOrdersAndPositions: (candle: CandleData) => {
        const { orders, positions, balance } = get();
        
        for (const order of orders) {
          if (order.status === 'pending') {
            get().processOrder(order.id, candle);
          }
        }

        for (const pos of positions) {
          if (pos.closed_at) continue;
          
          let shouldClose = false;
          let closePrice = candle.close;

          if (pos.stop_loss) {
            if (pos.side === 'buy' && candle.low <= pos.stop_loss) {
              shouldClose = true;
              closePrice = pos.stop_loss;
            } else if (pos.side === 'sell' && candle.high >= pos.stop_loss) {
              shouldClose = true;
              closePrice = pos.stop_loss;
            }
          }

          if (pos.take_profit) {
            if (pos.side === 'buy' && candle.high >= pos.take_profit) {
              shouldClose = true;
              closePrice = pos.take_profit;
            } else if (pos.side === 'sell' && candle.low <= pos.take_profit) {
              shouldClose = true;
              closePrice = pos.take_profit;
            }
          }

          if (shouldClose) {
            get().closePosition(pos.id, closePrice);
          }
        }

        let unrealizedPnl = 0;
        const openPositions = positions.filter(p => !p.closed_at);
        
        for (const pos of openPositions) {
          if (pos.side === 'buy') {
            unrealizedPnl += (candle.close - pos.entry_price) * pos.amount;
          } else {
            unrealizedPnl += (pos.entry_price - candle.close) * pos.amount;
          }
        }
        
        set({ unrealizedPnl });
      },

      openPosition: (positionData) => {
        const state = get();
        const { balance } = state;
        
        const position: Position = {
          ...positionData,
          id: crypto.randomUUID(),
          unrealized_pnl: 0,
          realized_pnl: 0,
          closed_at: null,
          orders: [],
        };

        const cost = positionData.amount * positionData.entry_price;
        const newBalance = positionData.side === 'buy' 
          ? balance - cost 
          : balance + cost;

        set((s) => ({ 
          positions: [...s.positions, position],
          balance: newBalance,
        }));

        return position;
      },

      closePosition: (positionId, price) => {
        const state = get();
        const position = state.positions.find(p => p.id === positionId);
        if (!position || position.closed_at) return;

        const pnl = position.side === 'buy'
          ? (price - position.entry_price) * position.amount
          : (position.entry_price - price) * position.amount;

        const closeValue = position.amount * price;
        const newBalance = position.side === 'sell'
          ? state.balance - closeValue
          : state.balance + closeValue;

        set((s) => ({
          positions: s.positions.map(p => 
            p.id === positionId
              ? { 
                ...p, 
                closed_at: new Date().toISOString(),
                closed_price: price,
                realized_pnl: p.realized_pnl + pnl,
              }
              : p
          ),
          balance: newBalance,
          realizedPnl: s.realizedPnl + pnl,
        }));
      },

      updatePositionTP: (positionId, takeProfit) => {
        set((state) => ({
          positions: state.positions.map(p =>
            p.id === positionId ? { ...p, take_profit: takeProfit } : p
          ),
        }));
      },

      updatePositionSL: (positionId, stopLoss) => {
        set((state) => ({
          positions: state.positions.map(p =>
            p.id === positionId ? { ...p, stop_loss: stopLoss } : p
          ),
        }));
      },

      calculatePnL: () => {
        const { positions, unrealizedPnl, realizedPnl } = get();
        const closedPnL = positions
          .filter(p => p.closed_at)
          .reduce((sum, p) => sum + p.realized_pnl, 0);
        
        return {
          unrealized: unrealizedPnl,
          realized: closedPnL + realizedPnl,
        };
      },

      getVisibleCandles: () => {
        const { candles, currentIndex } = get();
        return candles.slice(0, currentIndex + 1);
      },

      getCurrentCandle: () => {
        const { candles, currentIndex } = get();
        return candles[currentIndex] || null;
      },

      getDisplayedCandle: (aggregatedTimeframe: string) => {
        const { candles, currentIndex } = get();
        const visibleCandles = candles.slice(0, currentIndex + 1);
        
        const minutes = { '1m': 1, '5m': 5, '15m': 15, '30m': 30, '1h': 60, '4h': 240, '1d': 1440 }[aggregatedTimeframe] || 60;
        
        const bucketMap = new Map<string, CandleData>();
        for (const c of visibleCandles) {
          if (!c.time) continue;
          const candleTime = new Date(c.time).getTime();
          const bucketTimeMs = Math.floor(candleTime / (minutes * 60000)) * (minutes * 60000);
          const bucketTime = new Date(bucketTimeMs).toISOString();
          
          const existing = bucketMap.get(bucketTime);
          if (existing) {
            existing.high = Math.max(existing.high, c.high);
            existing.low = Math.min(existing.low, c.low);
            existing.close = c.close;
            existing.volume += c.volume;
          } else {
            bucketMap.set(bucketTime, { ...c, time: bucketTime });
          }
        }
        
        const sorted = [...bucketMap.values()].sort((a, b) => new Date(a.time).getTime() - new Date(b.time).getTime());
        return sorted[sorted.length - 1] || null;
      },
    }),
    {
      name: 'replay-storage',
      partialize: (state) => ({
        initialBalance: state.initialBalance,
        positions: state.positions,
        orders: state.orders,
        balance: state.balance,
        realizedPnl: state.realizedPnl,
      }),
    }
  )
);