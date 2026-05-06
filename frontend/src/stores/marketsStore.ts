import { create } from 'zustand';

export interface Exchange {
  id: string;
  name: string;
  color: string;
}

export interface Symbol {
  symbol: string;
  base: string;
  quote: string;
  price?: number;
  change_24h?: number;
  volume_24h?: number;
}

interface MarketsState {
  exchanges: Exchange[];
  symbols: Symbol[];
  selectedExchange: string;
  searchQuery: string;
  isLoading: boolean;
  error: string | null;
  
  fetchExchanges: () => Promise<void>;
  fetchSymbols: (exchange: string, search?: string) => Promise<void>;
  setSelectedExchange: (exchange: string) => void;
  setSearchQuery: (query: string) => void;
  clearError: () => void;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export const useMarketsStore = create<MarketsState>((set, get) => ({
  exchanges: [],
  symbols: [],
  selectedExchange: 'binance',
  searchQuery: '',
  isLoading: false,
  error: null,

  fetchExchanges: async () => {
    set({ isLoading: true, error: null });
    try {
      const response = await fetch(`${API_BASE}/api/v1/markets/exchanges`);
      if (!response.ok) throw new Error('Failed to fetch exchanges');
      
      const data = await response.json();
      set({ exchanges: data.exchanges || [], isLoading: false });
    } catch (error) {
      set({ 
        error: error instanceof Error ? error.message : 'Failed to fetch exchanges',
        isLoading: false 
      });
    }
  },

  fetchSymbols: async (exchange, search) => {
    set({ isLoading: true, error: null });
    try {
      const url = search 
        ? `${API_BASE}/api/v1/markets/symbols?exchange=${exchange}&search=${encodeURIComponent(search)}`
        : `${API_BASE}/api/v1/markets/symbols?exchange=${exchange}`;
      
      const response = await fetch(url);
      if (!response.ok) throw new Error('Failed to fetch symbols');
      
      const data = await response.json();
      set({ symbols: data.symbols || [], isLoading: false });
    } catch (error) {
      set({ 
        error: error instanceof Error ? error.message : 'Failed to fetch symbols',
        isLoading: false 
      });
    }
  },

  setSelectedExchange: (exchange) => {
    set({ selectedExchange: exchange, symbols: [] });
    get().fetchSymbols(exchange);
  },

  setSearchQuery: (query) => {
    set({ searchQuery: query });
    const { selectedExchange } = get();
    get().fetchSymbols(selectedExchange, query);
  },

  clearError: () => set({ error: null }),
}));