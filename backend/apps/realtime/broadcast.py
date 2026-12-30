"""Safe Django Channels group broadcasting helpers for Staff, Waiter, Kitchen, Admin, and Customer dashboards."""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

logger = logging.getLogger(__name__)


def _push_to_group(group_name: str, payload: dict) -> None:
    try:
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        async_to_sync(channel_layer.group_send)(
            group_name,
            {
                "type": "smartdine.event",
                "payload": payload,
            },
        )
    except Exception as exc:  # pragma: no cover - defensive fallback when layer unavailable
        logger.debug("WebSocket broadcast skipped for %s: %s", group_name, exc)


def _base_payload(event_type: str, message: str, **extra) -> dict:
    return {
        "event": event_type,
        "message": message,
        "timestamp": timezone.now().isoformat(),
        **extra,
    }


def broadcast_order_event(order, event_type: str, message: str) -> None:
    """Broadcast order lifecycle updates across Kitchen, assigned Waiter, Admin, and Customer table groups."""
    payload = _base_payload(
        event_type,
        message,
        order_id=order.id,
        order_number=order.order_number,
        order_status=order.status,
        table_id=order.table_id,
        table_number=order.table.table_number,
    )
    _push_to_group("role_admin", payload)
    _push_to_group("role_kitchen", payload)
    if order.table.assigned_waiter_id:
        _push_to_group(f"waiter_{order.table.assigned_waiter_id}", payload)
    else:
        _push_to_group("role_waiter", payload)
    _push_to_group(f"table_{order.table_id}", payload)


def broadcast_table_event(table, event_type: str, message: str, **extra) -> None:
    """Broadcast table status, cleaning, payment, or customer support request updates."""
    payload = _base_payload(
        event_type,
        message,
        table_id=table.id,
        table_number=table.table_number,
        table_status=table.status,
        cleaning_status=getattr(table, "cleaning_status", "NONE"),
        **extra,
    )
    _push_to_group("role_admin", payload)
    if getattr(table, "assigned_waiter_id", None):
        _push_to_group(f"waiter_{table.assigned_waiter_id}", payload)
    else:
        _push_to_group("role_waiter", payload)
    _push_to_group(f"table_{table.id}", payload)


def broadcast_complaint_event(complaint, event_type: str, message: str) -> None:
    """Broadcast complaint creation, Admin escalation, and resolution responses."""
    payload = _base_payload(
        event_type,
        message,
        complaint_id=complaint.id,
        complaint_number=complaint.complaint_number,
        priority=complaint.priority,
        status=complaint.status,
        table_id=complaint.table_id,
        table_number=complaint.table.table_number,
        order_id=complaint.order_id,
    )
    _push_to_group("role_admin", payload)
    if complaint.table.assigned_waiter_id:
        _push_to_group(f"waiter_{complaint.table.assigned_waiter_id}", payload)
    if complaint.raised_by_id and complaint.raised_by_id != complaint.table.assigned_waiter_id:
        _push_to_group(f"waiter_{complaint.raised_by_id}", payload)
