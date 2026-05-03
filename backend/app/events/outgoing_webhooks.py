"""Outgoing webhook service for Discord/Telegram execution notifications."""

import asyncio
import aiohttp
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel


class NotificationType(str, Enum):
    """Types of notifications to send."""

    TRADE_EXECUTED = "trade_executed"
    ORDER_FILLED = "order_filled"
    POSITION_OPENED = "position_opened"
    POSITION_CLOSED = "position_closed"
    STOP_LOSS_HIT = "stop_loss_hit"
    TAKE_PROFIT_HIT = "take_profit_hit"
    SIGNAL_RECEIVED = "signal_received"
    ERROR = "error"
    BACKTEST_COMPLETE = "backtest_complete"
    OPTIMIZATION_COMPLETE = "optimization_complete"


class OutgoingWebhookConfig(BaseModel):
    """Configuration for outgoing webhook."""

    workspace_id: UUID
    discord_webhook_url: Optional[str] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    enabled: bool = True


class WebhookMessage(BaseModel):
    """Formatted webhook message."""

    title: str
    description: str
    fields: Dict[str, Any] = {}
    color: Optional[int] = None
    footer: Optional[str] = None


class OutgoingWebhookService:
    """Service for sending outgoing webhook notifications to Discord/Telegram."""

    DISCORD_COLORS = {
        "green": 0x00FF00,
        "red": 0xFF0000,
        "yellow": 0xFFFF00,
        "blue": 0x0000FF,
        "orange": 0xFFA500,
    }

    def __init__(self):
        self._configs: Dict[UUID, OutgoingWebhookConfig] = {}
        self._session: Optional[aiohttp.ClientSession] = None

    async def start(self) -> None:
        """Initialize HTTP session."""
        self._session = aiohttp.ClientSession()

    async def stop(self) -> None:
        """Close HTTP session."""
        if self._session:
            await self._session.close()
        self._session = None

    def register_workspace(self, config: OutgoingWebhookConfig) -> None:
        """Register a workspace for webhook notifications."""
        self._configs[config.workspace_id] = config

    def unregister_workspace(self, workspace_id: UUID) -> None:
        """Unregister a workspace from webhook notifications."""
        self._configs.pop(workspace_id, None)

    async def notify(
        self,
        workspace_id: UUID,
        notification_type: NotificationType,
        message: WebhookMessage,
    ) -> bool:
        """Send notification to Discord/Telegram."""
        config = self._configs.get(workspace_id)
        if not config or not config.enabled:
            return False

        if config.discord_webhook_url:
            await self._send_discord(config.discord_webhook_url, message)

        if config.telegram_bot_token and config.telegram_chat_id:
            await self._send_telegram(
                config.telegram_bot_token,
                config.telegram_chat_id,
                message,
            )

        return True

    async def _send_discord(self, webhook_url: str, message: WebhookMessage) -> bool:
        """Send message to Discord webhook."""
        if not self._session:
            return False

        embed = {
            "title": message.title,
            "description": message.description,
            "color": message.color or self.DISCORD_COLORS.get("blue", 0x0000FF),
            "fields": [
                {"name": k, "value": str(v), "inline": True}
                for k, v in message.fields.items()
            ],
        }
        if message.footer:
            embed["footer"] = {"text": message.footer}

        payload = {"embeds": [embed]}

        try:
            async with self._session.post(webhook_url, json=payload) as resp:
                return resp.status in (200, 204)
        except Exception:
            return False

    async def _send_telegram(
        self,
        bot_token: str,
        chat_id: str,
        message: WebhookMessage,
    ) -> bool:
        """Send message to Telegram bot."""
        if not self._session:
            return False

        text = f"*{message.title}*\n\n{message.description}"
        if message.fields:
            text += "\n\n"
            for k, v in message.fields.items():
                text += f"*{k}:* {v}\n"

        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "Markdown",
        }

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

        try:
            async with self._session.post(url, json=payload) as resp:
                return resp.status == 200
        except Exception:
            return False

    def format_trade_notification(
        self,
        notification_type: NotificationType,
        trade_data: Dict[str, Any],
    ) -> WebhookMessage:
        """Format trade notification message."""
        action = trade_data.get("action", "").upper()
        symbol = trade_data.get("symbol", "")
        amount = trade_data.get("amount", 0)
        price = trade_data.get("price") or trade_data.get("filled_price") or "Market"
        pnl = trade_data.get("realized_pnl", 0)

        titles = {
            NotificationType.TRADE_EXECUTED: f"Trade Executed: {action}",
            NotificationType.ORDER_FILLED: f"Order Filled: {action}",
            NotificationType.POSITION_OPENED: f"Position Opened: {symbol}",
            NotificationType.POSITION_CLOSED: f"Position Closed: {symbol}",
            NotificationType.STOP_LOSS_HIT: f"Stop Loss Hit: {symbol}",
            NotificationType.TAKE_PROFIT_HIT: f"Take Profit Hit: {symbol}",
            NotificationType.SIGNAL_RECEIVED: f"Signal Received: {action}",
        }

        descriptions = {
            NotificationType.TRADE_EXECUTED: f"{action} {amount} {symbol} @ {price}",
            NotificationType.ORDER_FILLED: f"Order filled for {symbol}",
            NotificationType.POSITION_OPENED: f"Long position opened: {amount} {symbol}",
            NotificationType.POSITION_CLOSED: f"Position closed for {symbol}. PnL: {pnl}",
            NotificationType.STOP_LOSS_HIT: f"Stop loss triggered for {symbol}. Loss: {pnl}",
            NotificationType.TAKE_PROFIT_HIT: f"Take profit triggered for {symbol}. PnL: {pnl}",
            NotificationType.SIGNAL_RECEIVED: f"Incoming signal: {action} {symbol}",
        }

        color_map = {
            "buy": "green",
            "long": "green",
            "sell": "red",
            "close": "red",
        }
        color = self.DISCORD_COLORS.get(color_map.get(action.lower(), "blue"), 0x0000FF)

        return WebhookMessage(
            title=titles.get(notification_type, "Trade Notification"),
            description=descriptions.get(notification_type, ""),
            fields=trade_data,
            color=color,
        )

    def format_error_notification(
        self,
        error_message: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> WebhookMessage:
        """Format error notification message."""
        return WebhookMessage(
            title="Error Occurred",
            description=error_message,
            fields=details or {},
            color=self.DISCORD_COLORS.get("red", 0xFF0000),
        )

    def format_backtest_complete(
        self,
        workspace_id: UUID,
        metrics: Dict[str, Any],
    ) -> WebhookMessage:
        """Format backtest complete notification."""
        total_return = metrics.get("total_return", 0)
        win_rate = metrics.get("win_rate", 0)
        total_trades = metrics.get("total_trades", 0)
        max_drawdown = metrics.get("max_drawdown", 0)

        return WebhookMessage(
            title="Backtest Complete",
            description=f"Results for workspace {workspace_id}",
            fields={
                "Total Return": f"{total_return:.2f}%",
                "Win Rate": f"{win_rate:.2f}%",
                "Total Trades": total_trades,
                "Max Drawdown": f"{max_drawdown:.2f}%",
            },
            color=self.DISCORD_COLORS.get(
                "green" if total_return > 0 else "red",
                0x0000FF,
            ),
        )


outgoing_webhook_service = OutgoingWebhookService()