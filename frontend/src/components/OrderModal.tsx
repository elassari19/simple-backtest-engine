'use client';

import { useState, useEffect, useCallback } from 'react';
import { useReplayStore, Order, OrderSide, OrderType, Position } from '@/stores/replayStore';

const SPEED_OPTIONS = [0.1, 0.25, 0.5, 1, 2, 4, 8, 10];

interface OrderModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function OrderModal({ isOpen, onClose }: OrderModalProps) {
  const {
    pair,
    replayMode,
    currentIndex,
    playbackSpeed,
    status,
    balance,
    initialBalance,
    unrealizedPnl,
    realizedPnl,
    positions,
    orders,
    setReplayMode,
    setCurrentIndex,
    setPlaybackSpeed,
    togglePlayback,
    goToStart,
    goToEnd,
    stepForward,
    createOrder,
    cancelOrder,
    openPosition,
    closePosition,
    updatePositionTP,
    updatePositionSL,
    calculatePnL,
    setInitialBalance,
    resetBalance,
  } = useReplayStore();

  const [activeTab, setActiveTab] = useState<'orders' | 'positions' | 'new-order'>('orders');
  const [isEditingBalance, setIsEditingBalance] = useState(false);
  const [balanceInput, setBalanceInput] = useState(initialBalance.toString());
  const [orderForm, setOrderForm] = useState({
    order_type: 'market' as OrderType,
    side: 'buy' as OrderSide,
    amount: '',
    price: '',
    stop_price: '',
    stop_loss: '',
    take_profit: '',
  });

  const { unrealized, realized } = calculatePnL();
  const totalPnl = unrealized + realized;

  const handleCreateOrder = () => {
    if (!orderForm.amount) return;

    createOrder({
      symbol: pair,
      order_type: orderForm.order_type,
      side: orderForm.side,
      amount: parseFloat(orderForm.amount),
      price: orderForm.price ? parseFloat(orderForm.price) : null,
      stop_price: null,
      stop_loss: orderForm.stop_loss ? parseFloat(orderForm.stop_loss) : null,
      take_profit: orderForm.take_profit ? parseFloat(orderForm.take_profit) : null,
    });

    setOrderForm({
      order_type: 'market',
      side: 'buy',
      amount: '',
      price: '',
      stop_price: '',
      stop_loss: '',
      take_profit: '',
    });
    setActiveTab('orders');
  };

  const handleQuickTrade = (side: OrderSide) => {
    const currentCandle = useReplayStore.getState().getCurrentCandle();
    if (!currentCandle) return;

    openPosition({
      symbol: pair,
      side,
      amount: parseFloat(orderForm.amount) || 0.001,
      entry_price: currentCandle.close,
      opened_at: new Date().toISOString(),
      stop_loss: orderForm.stop_loss ? parseFloat(orderForm.stop_loss) : null,
      take_profit: orderForm.take_profit ? parseFloat(orderForm.take_profit) : null,
    });
  };

  useEffect(() => {
    if (!replayMode || status !== 'playing') return;

    const interval = setInterval(() => {
      stepForward();
    }, 1000 / playbackSpeed);

    return () => clearInterval(interval);
  }, [replayMode, status, playbackSpeed, stepForward]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50" onClick={onClose}>
      <div 
        className="bg-[#1e222d] border border-[#2a2e39] rounded-lg w-[500px] max-h-[80vh] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between p-4 border-b border-[#2a2e39]">
          <div className="flex items-center gap-2">
            <button
              onClick={goToStart}
              className="p-2 hover:bg-[#2a2e39] rounded transition-colors"
              title="Go to start"
            >
              <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                <path d="M6 6h2v12H6zm3.5 6l8.5 6V6z"/>
              </svg>
            </button>
            <button
              onClick={togglePlayback}
              className={`p-2 rounded transition-colors ${
                status === 'playing' ? 'bg-[#2962ff] hover:bg-[#1e53e5]' : 'hover:bg-[#2a2e39]'
              }`}
              title={status === 'playing' ? 'Pause' : 'Play'}
            >
              {status === 'playing' ? (
                <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z"/>
                </svg>
              ) : (
                <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M8 5v14l11-7z"/>
                </svg>
              )}
            </button>
            <button
              onClick={goToEnd}
              className="p-2 hover:bg-[#2a2e39] rounded transition-colors"
              title="Go to end"
            >
              <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                <path d="M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z"/>
              </svg>
            </button>
            <div className="flex items-center gap-1 ml-2">
              <span className="text-xs text-gray-400">Speed:</span>
              <select
                value={playbackSpeed}
                onChange={(e) => setPlaybackSpeed(parseFloat(e.target.value))}
                className="bg-[#2a2e39] border-none rounded px-2 py-1 text-sm"
              >
                {SPEED_OPTIONS.map((s) => (
                  <option key={s} value={s}>{s}x</option>
                ))}
              </select>
            </div>
          </div>
          <button
            onClick={() => setReplayMode(false)}
            className="text-gray-400 hover:text-white"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12"/>
            </svg>
          </button>
        </div>

        <div className="flex items-center justify-between px-4 py-2 bg-[#131722] text-sm">
          <div className="flex items-center gap-4">
            <div className="flex items-center gap-1">
              <span className="text-gray-400">Balance: </span>
              {isEditingBalance ? (
                <div className="flex items-center gap-1">
                  <input
                    type="number"
                    value={balanceInput}
                    onChange={(e) => setBalanceInput(e.target.value)}
                    className="w-20 px-2 py-0.5 bg-[#131722] rounded text-sm text-white outline-none focus:ring-1 focus:ring-[#2962ff]"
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
                  <button
                    onClick={() => resetBalance()}
                    className="text-gray-400 hover:text-white text-xs ml-1"
                    title="Reset to initial"
                  >
                    ↺
                  </button>
                </div>
              ) : (
                <span 
                  className="text-white font-medium cursor-pointer hover:text-[#2962ff]"
                  onClick={() => setIsEditingBalance(true)}
                >
                  {balance.toFixed(2)} USDT
                </span>
              )}
            </div>
            <div>
              <span className="text-gray-400">Unrealized: </span>
              <span className={unrealized >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                {unrealized >= 0 ? '+' : ''}{unrealized.toFixed(2)} USDT
              </span>
            </div>
            <div>
              <span className="text-gray-400">Realized: </span>
              <span className={realized >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                {realized >= 0 ? '+' : ''}{realized.toFixed(2)} USDT
              </span>
            </div>
          </div>
          <div>
            <span className="text-gray-400">Total PnL: </span>
            <span className={`font-medium ${totalPnl >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}`}>
              {totalPnl >= 0 ? '+' : ''}{totalPnl.toFixed(2)} USDT
            </span>
          </div>
        </div>

        <div className="flex border-b border-[#2a2e39]">
          {['orders', 'positions', 'new-order'].map((tab) => (
            <button
              key={tab}
              onClick={() => setActiveTab(tab as typeof activeTab)}
              className={`flex-1 px-4 py-2 text-sm transition-colors ${
                activeTab === tab
                  ? 'text-white border-b-2 border-[#2962ff]'
                  : 'text-gray-400 hover:text-white'
              }`}
            >
              {tab === 'orders' ? 'Orders' : tab === 'positions' ? 'Positions' : 'New Order'}
            </button>
          ))}
        </div>

        <div className="p-4 max-h-[400px] overflow-y-auto">
          {activeTab === 'orders' && (
            <div className="space-y-2">
              {orders.length === 0 ? (
                <div className="text-gray-400 text-center py-4">No orders</div>
              ) : (
                orders.map((order) => (
                  <div
                    key={order.id}
                    className="flex items-center justify-between p-2 bg-[#131722] rounded"
                  >
                    <div>
                      <span className={order.side === 'buy' ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                        {order.side.toUpperCase()}
                      </span>
                      <span className="text-white ml-2">{order.amount} {pair}</span>
                      <span className="text-gray-400 ml-2">{order.order_type}</span>
                      {order.price && <span className="text-gray-400 ml-1">@{order.price}</span>}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className={`text-sm ${
                        order.status === 'filled' ? 'text-[#26a69a]' :
                        order.status === 'cancelled' ? 'text-gray-400' :
                        'text-yellow-500'
                      }`}>
                        {order.status}
                      </span>
                      {order.status === 'pending' && (
                        <button
                          onClick={() => cancelOrder(order.id)}
                          className="text-gray-400 hover:text-[#ef5350]"
                        >
                          Cancel
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === 'positions' && (
            <div className="space-y-2">
              {positions.filter(p => !p.closed_at).length === 0 ? (
                <div className="text-gray-400 text-center py-4">No open positions</div>
              ) : (
                positions.filter(p => !p.closed_at).map((pos) => (
                  <div
                    key={pos.id}
                    className="p-2 bg-[#131722] rounded"
                  >
                    <div className="flex items-center justify-between">
                      <div>
                        <span className={pos.side === 'buy' ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                          {pos.side.toUpperCase()}
                        </span>
                        <span className="text-white ml-2">{pos.amount} {pair}</span>
                        <span className="text-gray-400 ml-2">@{pos.entry_price.toFixed(2)}</span>
                      </div>
                      <span className={pos.unrealized_pnl >= 0 ? 'text-[#26a69a]' : 'text-[#ef5350]'}>
                        {pos.unrealized_pnl >= 0 ? '+' : ''}{pos.unrealized_pnl.toFixed(2)} USDT
                      </span>
                    </div>
                    <div className="flex items-center gap-4 mt-1 text-xs text-gray-400">
                      {pos.stop_loss && <span>SL: {pos.stop_loss}</span>}
                      {pos.take_profit && <span>TP: {pos.take_profit}</span>}
                    </div>
                    <div className="flex gap-2 mt-2">
                      <button
                        onClick={() => closePosition(pos.id, 0)}
                        className="text-xs px-2 py-1 bg-[#2a2e39] rounded hover:bg-[#3a3f4b]"
                      >
                        Close
                      </button>
                      <button
                        onClick={() => updatePositionTP(pos.id, null)}
                        className="text-xs px-2 py-1 bg-[#2a2e39] rounded hover:bg-[#3a3f4b]"
                      >
                        Clear TP
                      </button>
                      <button
                        onClick={() => updatePositionSL(pos.id, null)}
                        className="text-xs px-2 py-1 bg-[#2a2e39] rounded hover:bg-[#3a3f4b]"
                      >
                        Clear SL
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === 'new-order' && (
            <div className="space-y-4">
              <div>
                <label className="text-sm text-gray-400">Order Type</label>
                <div className="flex gap-2 mt-1">
                  {(['market', 'limit', 'stop'] as const).map((type) => (
                    <button
                      key={type}
                      onClick={() => setOrderForm({ ...orderForm, order_type: type })}
                      className={`flex-1 py-2 rounded text-sm ${
                        orderForm.order_type === type
                          ? 'bg-[#2962ff]'
                          : 'bg-[#2a2e39] hover:bg-[#3a3f4b]'
                      }`}
                    >
                      {type.toUpperCase()}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="text-sm text-gray-400">Side</label>
                <div className="flex gap-2 mt-1">
                  <button
                    onClick={() => setOrderForm({ ...orderForm, side: 'buy' })}
                    className={`flex-1 py-2 rounded text-sm ${
                      orderForm.side === 'buy'
                        ? 'bg-[#26a69a]'
                        : 'bg-[#2a2e39] hover:bg-[#3a3f4b]'
                    }`}
                  >
                    BUY
                  </button>
                  <button
                    onClick={() => setOrderForm({ ...orderForm, side: 'sell' })}
                    className={`flex-1 py-2 rounded text-sm ${
                      orderForm.side === 'sell'
                        ? 'bg-[#ef5350]'
                        : 'bg-[#2a2e39] hover:bg-[#3a3f4b]'
                    }`}
                  >
                    SELL
                  </button>
                </div>
              </div>

              <div>
                <label className="text-sm text-gray-400">Amount ({pair.replace('USDT', '')})</label>
                <input
                  type="number"
                  value={orderForm.amount}
                  onChange={(e) => setOrderForm({ ...orderForm, amount: e.target.value })}
                  placeholder="0.001"
                  className="w-full mt-1 px-3 py-2 bg-[#131722] rounded text-white outline-none focus:ring-1 focus:ring-[#2962ff]"
                />
              </div>

              {orderForm.order_type === 'limit' && (
                <div>
                  <label className="text-sm text-gray-400">Price</label>
                  <input
                    type="number"
                    value={orderForm.price}
                    onChange={(e) => setOrderForm({ ...orderForm, price: e.target.value })}
                    placeholder="Price"
                    className="w-full mt-1 px-3 py-2 bg-[#131722] rounded text-white outline-none focus:ring-1 focus:ring-[#2962ff]"
                  />
                </div>
              )}

              {orderForm.order_type === 'stop' && (
                <div>
                  <label className="text-sm text-gray-400">Stop Price</label>
                  <input
                    type="number"
                    value={orderForm.stop_price}
                    onChange={(e) => setOrderForm({ ...orderForm, stop_price: e.target.value })}
                    placeholder="Stop Price"
                    className="w-full mt-1 px-3 py-2 bg-[#131722] rounded text-white outline-none focus:ring-1 focus:ring-[#2962ff]"
                  />
                </div>
              )}

              <div>
                <label className="text-sm text-gray-400">Stop Loss (optional)</label>
                <input
                  type="number"
                  value={orderForm.stop_loss}
                  onChange={(e) => setOrderForm({ ...orderForm, stop_loss: e.target.value })}
                  placeholder="Stop Loss"
                  className="w-full mt-1 px-3 py-2 bg-[#131722] rounded text-white outline-none focus:ring-1 focus:ring-[#2962ff]"
                />
              </div>

              <div>
                <label className="text-sm text-gray-400">Take Profit (optional)</label>
                <input
                  type="number"
                  value={orderForm.take_profit}
                  onChange={(e) => setOrderForm({ ...orderForm, take_profit: e.target.value })}
                  placeholder="Take Profit"
                  className="w-full mt-1 px-3 py-2 bg-[#131722] rounded text-white outline-none focus:ring-1 focus:ring-[#2962ff]"
                />
              </div>

              <div className="flex gap-2">
                <button
                  onClick={handleCreateOrder}
                  className="flex-1 py-2 bg-[#2962ff] rounded hover:bg-[#1e53e5]"
                >
                  Create Order
                </button>
                <button
                  onClick={() => handleQuickTrade(orderForm.side)}
                  className={`flex-1 py-2 rounded ${
                    orderForm.side === 'buy'
                      ? 'bg-[#26a69a] hover:bg-[#1e8880]'
                      : 'bg-[#ef5350] hover:bg-[#d32f2f]'
                  }`}
                >
                  {orderForm.side === 'buy' ? 'BUY' : 'SELL'} Market
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}