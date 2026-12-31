import {
  AlertTriangle,
  ArrowRightLeft,
  Ban,
  CheckCircle2,
  ChefHat,
  Clock,
  Flame,
  PackageCheck,
  RefreshCw,
  SlidersHorizontal,
  User,
  Utensils,
  X,
  XCircle,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  fetchKitchenOrders,
  markKitchenItemUnavailable,
  updateKitchenItemStatus,
  updateKitchenOrderStatus,
} from "../../api/kitchenApi";
import Navbar from "../../components/common/Navbar";
import StatusBadge from "../../components/common/StatusBadge";
import { useSmartDineSocket } from "../../hooks/useSmartDineSocket";

const UNAVAILABLE_REASONS = [
  { value: "OUT_OF_STOCK", label: "Out of Stock" },
  { value: "INGREDIENTS_NOT_AVAILABLE", label: "Ingredients Not Available" },
  { value: "EQUIPMENT_ISSUE", label: "Equipment/Machine Issue" },
  { value: "TEMPORARILY_UNAVAILABLE", label: "Temporarily Unavailable" },
  { value: "OTHER", label: "Other (with remarks)" },
];

const FILTER_TABS = [
  { key: "ACTIVE", label: "All Active" },
  { key: "PENDING", label: "Pending" },
  { key: "IN_PROGRESS", label: "Accepted / Preparing" },
  { key: "READY", label: "Ready to Serve" },
  { key: "CLOSED", label: "Served / Rejected" },
];

function extractError(err) {
  const statusCode = err?.response?.status;
  if (statusCode === 401 || statusCode === 403) {
    return "Kitchen authorization failed (session expired or another role logged into this browser). Please log in again as KITCHEN staff.";
  }
  const data = err?.response?.data;
  if (!data) return "Action failed. Please try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  if (data.rejection_reason) return [].concat(data.rejection_reason)[0];
  if (data.remarks) return [].concat(data.remarks)[0];
  if (data.reason_code) return [].concat(data.reason_code)[0];
  return JSON.stringify(data);
}

export default function KitchenDashboardPage() {
  const [orders, setOrders] = useState([]);
  const [activeTab, setActiveTab] = useState("ACTIVE");
  const [loading, setLoading] = useState(true);
  const [updatingOrderId, setUpdatingOrderId] = useState(null);
  const [updatingItemId, setUpdatingItemId] = useState(null);
  const [rejectModalOrder, setRejectModalOrder] = useState(null);
  const [rejectionReason, setRejectionReason] = useState("");
  const [rejectError, setRejectError] = useState("");
  const [unavailTarget, setUnavailTarget] = useState(null);
  const [unavailReason, setUnavailReason] = useState("OUT_OF_STOCK");
  const [unavailRemarks, setUnavailRemarks] = useState("");
  const [markMenuUnavail, setMarkMenuUnavail] = useState(false);
  const [unavailError, setUnavailError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState(null);

  const loadOrders = async (showSpinner = false) => {
    if (showSpinner) setLoading(true);
    try {
      const data = await fetchKitchenOrders("ALL");
      setOrders(Array.isArray(data) ? data : []);
      if (showSpinner) setError("");
      setLastUpdated(new Date());
    } catch (err) {
      setError(extractError(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOrders(true);
    const interval = setInterval(() => {
      loadOrders(false);
    }, 5000);
    return () => clearInterval(interval);
  }, []);

  useSmartDineSocket({
    mode: "staff",
    onEvent: () => loadOrders(false),
  });

  const counts = useMemo(
    () => ({
      ACTIVE: orders.filter((o) =>
        ["PENDING", "ACCEPTED", "PREPARING", "READY"].includes(o.status)
      ).length,
      PENDING: orders.filter((o) => o.status === "PENDING").length,
      IN_PROGRESS: orders.filter((o) => ["ACCEPTED", "PREPARING"].includes(o.status)).length,
      READY: orders.filter((o) => o.status === "READY").length,
      CLOSED: orders.filter((o) => ["SERVED", "REJECTED", "CANCELLED"].includes(o.status))
        .length,
    }),
    [orders]
  );

  const filteredOrders = useMemo(() => {
    if (activeTab === "PENDING") return orders.filter((o) => o.status === "PENDING");
    if (activeTab === "IN_PROGRESS")
      return orders.filter((o) => ["ACCEPTED", "PREPARING"].includes(o.status));
    if (activeTab === "READY") return orders.filter((o) => o.status === "READY");
    if (activeTab === "CLOSED")
      return orders
        .filter((o) => ["SERVED", "REJECTED", "CANCELLED"].includes(o.status))
        .slice()
        .reverse();
    return orders.filter((o) =>
      ["PENDING", "ACCEPTED", "PREPARING", "READY"].includes(o.status)
    );
  }, [orders, activeTab]);

  const handleStatusTransition = async (orderId, nextStatus) => {
    if (updatingOrderId === orderId) return;
    setUpdatingOrderId(orderId);
    setError("");
    setFeedback("");
    try {
      const updated = await updateKitchenOrderStatus(orderId, { status: nextStatus });
      setFeedback(`${updated.order_number} marked as ${updated.status}.`);
      await loadOrders(false);
    } catch (err) {
      setError(extractError(err));
      await loadOrders(false);
    } finally {
      setUpdatingOrderId(null);
    }
  };

  const handleConfirmReject = async (e) => {
    e.preventDefault();
    if (!rejectModalOrder || updatingOrderId === rejectModalOrder.id) return;
    const trimmed = rejectionReason.trim();
    if (!trimmed) {
      setRejectError("Please provide a reason for rejecting this order.");
      return;
    }

    setUpdatingOrderId(rejectModalOrder.id);
    setRejectError("");
    setError("");
    setFeedback("");
    try {
      const updated = await updateKitchenOrderStatus(rejectModalOrder.id, {
        status: "REJECTED",
        rejection_reason: trimmed,
      });
      setRejectModalOrder(null);
      setRejectionReason("");
      setFeedback(`${updated.order_number} rejected.`);
      await loadOrders(false);
    } catch (err) {
      setRejectError(extractError(err));
    } finally {
      setUpdatingOrderId(null);
    }
  };

  const openUnavailableModal = (order, item) => {
    setUnavailTarget({ order, item });
    setUnavailReason("OUT_OF_STOCK");
    setUnavailRemarks("");
    setMarkMenuUnavail(false);
    setUnavailError("");
  };

  const handleConfirmItemUnavailable = async (e) => {
    e.preventDefault();
    if (!unavailTarget || updatingItemId === unavailTarget.item.id) return;
    if (unavailReason === "OTHER" && !unavailRemarks.trim()) {
      setUnavailError("Remarks are mandatory when reason is 'Other'.");
      return;
    }
    setUpdatingItemId(unavailTarget.item.id);
    setUnavailError("");
    setError("");
    setFeedback("");
    try {
      const updated = await markKitchenItemUnavailable(unavailTarget.item.id, {
        reason_code: unavailReason,
        remarks: unavailRemarks.trim(),
        mark_menu_unavailable: markMenuUnavail,
      });
      setFeedback(
        `${unavailTarget.item.item_name_snapshot} on ${updated.order_number} marked unavailable. Customer notified to Cancel or Replace.`
      );
      setUnavailTarget(null);
      await loadOrders(false);
    } catch (err) {
      setUnavailError(extractError(err));
    } finally {
      setUpdatingItemId(null);
    }
  };

  const handleItemStatusStep = async (itemId, nextStatus) => {
    if (updatingItemId === itemId) return;
    setUpdatingItemId(itemId);
    setError("");
    setFeedback("");
    try {
      const updated = await updateKitchenItemStatus(itemId, { item_status: nextStatus });
      setFeedback(`Updated item preparation status on ${updated.order_number}.`);
      await loadOrders(false);
    } catch (err) {
      setError(extractError(err));
      await loadOrders(false);
    } finally {
      setUpdatingItemId(null);
    }
  };

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100">
      <Navbar title="Kitchen Display System" />
      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-700 bg-slate-800/80 p-4">
          <div className="flex items-center gap-3">
            <ChefHat className="h-7 w-7 text-amber-400" />
            <div>
              <h2 className="text-lg font-bold">Kitchen Display Queue</h2>
              <p className="text-xs text-slate-400">
                Accept, prepare, serve, or reject incoming table orders
                {lastUpdated ? ` • Synced ${lastUpdated.toLocaleTimeString()}` : ""}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => loadOrders(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-600 bg-slate-700 px-3 py-2 text-xs font-semibold text-slate-100 hover:bg-slate-600"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Queue
            </button>
            <Link
              to="/kitchen/menu"
              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Manage Item Availability
            </Link>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {FILTER_TABS.map((tab) => {
            const active = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                  active
                    ? "bg-amber-500 text-slate-950"
                    : "border border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                <span>{tab.label}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                    active ? "bg-slate-950/20 text-slate-950" : "bg-slate-900 text-slate-200"
                  }`}
                >
                  {counts[tab.key] || 0}
                </span>
              </button>
            );
          })}
        </div>

        {feedback && (
          <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/60 p-3 text-xs font-semibold text-emerald-200">
            {feedback}
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-red-500/40 bg-red-950/60 p-3 text-xs text-red-200">
            {error}
          </div>
        )}

        {loading ? (
          <div className="rounded-xl border border-slate-700 bg-slate-800 p-10 text-center text-sm text-slate-400">
            Loading kitchen queue...
          </div>
        ) : filteredOrders.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-700 bg-slate-800/50 p-12 text-center">
            <ChefHat className="mx-auto mb-3 h-10 w-10 text-slate-600" />
            <p className="text-sm font-semibold text-slate-300">No orders in this view</p>
            <p className="mt-1 text-xs text-slate-500">
              Incoming orders update automatically every 5 seconds.
            </p>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {filteredOrders.map((order) => {
              const busy = updatingOrderId === order.id;

              return (
                <div
                  key={order.id}
                  className="flex flex-col justify-between rounded-xl border border-slate-700 bg-slate-800 p-4 shadow-md"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2 border-b border-slate-700 pb-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="rounded-md bg-amber-500/20 px-2 py-0.5 text-xs font-bold text-amber-300">
                            Table {order.table_number}
                          </span>
                          <span className="font-mono text-xs text-slate-300">
                            {order.order_number}
                          </span>
                        </div>
                        <p className="mt-1.5 flex items-center gap-1.5 text-sm font-bold text-white">
                          <User className="h-3.5 w-3.5 text-slate-400" />
                          {order.customer_name || "Guest"}
                        </p>
                        <p className="mt-1 flex items-center gap-1 text-xs text-slate-400">
                          <Clock className="h-3.5 w-3.5" />
                          Created {new Date(order.created_at).toLocaleTimeString()}
                        </p>
                      </div>
                      <StatusBadge value={order.status} />
                    </div>

                    <ul className="space-y-2 text-sm">
                      {order.items.map((item) => {
                        const isCancelledOrReplaced = ["CANCELLED", "REPLACED"].includes(
                          item.item_status
                        );
                        const isUnavailable = item.item_status === "UNAVAILABLE";
                        const canMarkUnavailable =
                          ["PENDING", "ACCEPTED", "PREPARING", "READY"].includes(order.status) &&
                          item.item_status === "ACTIVE";
                        const canStartPrep =
                          ["ACCEPTED", "PREPARING", "READY"].includes(order.status) &&
                          item.item_status === "ACTIVE";
                        const canMarkItemReady =
                          ["PREPARING", "READY"].includes(order.status) &&
                          item.item_status === "PREPARING";
                        const itemBusy = updatingItemId === item.id;

                        return (
                          <li
                            key={item.id}
                            className={`rounded-lg px-3 py-2 text-slate-200 ${
                              isUnavailable
                                ? "border border-amber-500/50 bg-amber-950/40"
                                : isCancelledOrReplaced
                                  ? "border border-slate-700/60 bg-slate-900/30 opacity-60"
                                  : "bg-slate-900/60"
                            }`}
                          >
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <div className={isCancelledOrReplaced ? "line-through" : ""}>
                                <strong className="text-amber-300">{item.quantity}x</strong>{" "}
                                <span>{item.item_name_snapshot}</span>
                                {item.is_replacement && (
                                  <span className="ml-2 inline-flex items-center gap-1 rounded bg-indigo-500/20 px-1.5 py-0.5 text-[10px] font-bold text-indigo-300">
                                    <ArrowRightLeft className="h-2.5 w-2.5" />
                                    Replacement
                                  </span>
                                )}
                              </div>
                              <StatusBadge value={item.item_status || "ACTIVE"} />
                            </div>

                            {item.special_instructions && (
                              <p className="mt-1 text-xs italic text-amber-200/80">
                                Note: {item.special_instructions}
                              </p>
                            )}

                            {isUnavailable && (
                              <p className="mt-1.5 text-[11px] font-medium text-amber-300">
                                Unavailable ({item.unavailable_reason_label || item.unavailable_reason})
                                {item.unavailable_remarks ? ` — ${item.unavailable_remarks}` : ""} • Waiting
                                for customer Cancel / Replace choice
                              </p>
                            )}

                            {(canMarkUnavailable || canStartPrep || canMarkItemReady) && (
                              <div className="mt-2 flex flex-wrap gap-1.5">
                                {canMarkUnavailable && (
                                  <button
                                    type="button"
                                    disabled={itemBusy}
                                    onClick={() => openUnavailableModal(order, item)}
                                    className="inline-flex items-center gap-1 rounded-md border border-rose-500/40 bg-rose-950/60 px-2 py-1 text-[11px] font-semibold text-rose-200 hover:bg-rose-900/70 disabled:opacity-60"
                                  >
                                    <Ban className="h-3 w-3" />
                                    Item Unavailable
                                  </button>
                                )}
                                {canStartPrep && item.is_replacement && (
                                  <button
                                    type="button"
                                    disabled={itemBusy}
                                    onClick={() => handleItemStatusStep(item.id, "PREPARING")}
                                    className="inline-flex items-center gap-1 rounded-md bg-amber-500/90 px-2 py-1 text-[11px] font-bold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
                                  >
                                    <Flame className="h-3 w-3" />
                                    Prep Replacement
                                  </button>
                                )}
                                {canMarkItemReady && order.status === "READY" && (
                                  <button
                                    type="button"
                                    disabled={itemBusy}
                                    onClick={() => handleItemStatusStep(item.id, "READY")}
                                    className="inline-flex items-center gap-1 rounded-md bg-blue-600 px-2 py-1 text-[11px] font-bold text-white hover:bg-blue-500 disabled:opacity-60"
                                  >
                                    <PackageCheck className="h-3 w-3" />
                                    Mark Item Ready
                                  </button>
                                )}
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>

                    {order.notes && (
                      <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                        <strong>Order Note:</strong> {order.notes}
                      </div>
                    )}

                    {order.status === "REJECTED" && order.rejection_reason && (
                      <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                        <strong>Rejection Reason:</strong> {order.rejection_reason}
                        {order.rejected_by_name && (
                          <span className="block text-[11px] text-rose-300/80">
                            By {order.rejected_by_name}
                          </span>
                        )}
                      </div>
                    )}
                  </div>

                  <div className="mt-4 border-t border-slate-700 pt-3">
                    {order.status === "PENDING" && (
                      <div className="flex gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleStatusTransition(order.id, "ACCEPTED")}
                          className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-bold text-white hover:bg-emerald-500 disabled:opacity-60"
                        >
                          <CheckCircle2 className="h-4 w-4" />
                          {busy ? "Updating..." : "Accept Order"}
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            setRejectModalOrder(order);
                            setRejectionReason("");
                            setRejectError("");
                          }}
                          className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-rose-500/50 bg-rose-950/60 px-3 py-2 text-xs font-bold text-rose-200 hover:bg-rose-900/70 disabled:opacity-60"
                        >
                          <XCircle className="h-4 w-4" />
                          Reject Order
                        </button>
                      </div>
                    )}

                    {order.status === "ACCEPTED" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleStatusTransition(order.id, "PREPARING")}
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-amber-500 px-3 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
                      >
                        <Flame className="h-4 w-4" />
                        {busy ? "Updating..." : "Start Preparing"}
                      </button>
                    )}

                    {order.status === "PREPARING" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleStatusTransition(order.id, "READY")}
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-bold text-white hover:bg-blue-500 disabled:opacity-60"
                      >
                        <PackageCheck className="h-4 w-4" />
                        {busy ? "Updating..." : "Mark Ready"}
                      </button>
                    )}

                    {order.status === "READY" && (() => {
                      const blockingItems = order.items.filter((i) =>
                        ["UNAVAILABLE", "ACTIVE", "PREPARING"].includes(i.item_status)
                      );
                      const hasBlock = blockingItems.length > 0;
                      return (
                        <div className="space-y-2">
                          <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/50 px-3 py-2 text-xs text-emerald-200">
                            <p className="font-bold">READY — Waiting for Waiter Pickup</p>
                            <p className="text-[11px] text-emerald-300/90">
                              {order.assigned_waiter_name
                                ? `Assigned Waiter: ${order.assigned_waiter_name} (notified)`
                                : "No Waiter assigned to this table yet — Admin should assign a Waiter."}
                            </p>
                          </div>
                          {hasBlock && (
                            <p className="rounded-lg border border-amber-500/40 bg-amber-950/40 px-2.5 py-1.5 text-[11px] text-amber-200">
                              Resolve unavailable items or mark replacement items Ready before serving full order.
                            </p>
                          )}
                          <button
                            type="button"
                            disabled={busy || hasBlock}
                            onClick={() => handleStatusTransition(order.id, "SERVED")}
                            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-600 bg-slate-700/70 px-3 py-1.5 text-[11px] font-semibold text-slate-200 hover:bg-slate-600 disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            <Utensils className="h-3.5 w-3.5" />
                            {busy ? "Updating..." : "Fallback: Mark Served (Kitchen)"}
                          </button>
                        </div>
                      );
                    })()}

                    {["SERVED", "REJECTED", "CANCELLED"].includes(order.status) && (
                      <p className="text-center text-xs font-medium text-slate-400">
                        Order finalized ({order.status})
                      </p>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>

      {rejectModalOrder && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
          <div className="w-full max-w-md rounded-2xl border border-slate-700 bg-slate-800 p-6 shadow-2xl">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2.5 text-rose-400">
                <AlertTriangle className="h-5 w-5" />
                <div>
                  <h3 className="text-base font-bold text-white">
                    Reject Order {rejectModalOrder.order_number}
                  </h3>
                  <p className="text-xs text-slate-400">
                    Table {rejectModalOrder.table_number}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setRejectModalOrder(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-700 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleConfirmReject} className="mt-4 space-y-4">
              {rejectError && (
                <div className="rounded-xl border border-red-500/40 bg-red-950/60 p-3 text-xs text-red-200">
                  {rejectError}
                </div>
              )}

              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-300">
                  Mandatory Rejection Reason *
                </label>
                <textarea
                  rows={3}
                  required
                  value={rejectionReason}
                  onChange={(e) => setRejectionReason(e.target.value)}
                  placeholder="e.g., Fresh paneer out of stock, kitchen equipment maintenance"
                  className="w-full rounded-xl border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-rose-500 focus:outline-none"
                />
              </div>

              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={updatingOrderId === rejectModalOrder.id}
                  onClick={() => setRejectModalOrder(null)}
                  className="w-1/2 rounded-xl border border-slate-600 py-2.5 text-xs font-bold text-slate-300 hover:bg-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={updatingOrderId === rejectModalOrder.id}
                  className="w-1/2 rounded-xl bg-rose-600 py-2.5 text-xs font-bold text-white hover:bg-rose-500 disabled:opacity-60"
                >
                  {updatingOrderId === rejectModalOrder.id ? "Rejecting..." : "Confirm Reject"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {unavailTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
          <div className="w-full max-w-md rounded-2xl border border-slate-700 bg-slate-800 p-6 shadow-2xl">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2.5 text-amber-400">
                <Ban className="h-5 w-5" />
                <div>
                  <h3 className="text-base font-bold text-white">Mark Item Unavailable</h3>
                  <p className="text-xs text-slate-400">
                    {unavailTarget.order.order_number} • Table {unavailTarget.order.table_number}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setUnavailTarget(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-700 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-3 rounded-xl bg-slate-900/70 px-3 py-2 text-xs text-slate-200">
              <strong>{unavailTarget.item.quantity}x</strong> {unavailTarget.item.item_name_snapshot}
            </div>

            <form onSubmit={handleConfirmItemUnavailable} className="mt-4 space-y-4">
              {unavailError && (
                <div className="rounded-xl border border-red-500/40 bg-red-950/60 p-3 text-xs text-red-200">
                  {unavailError}
                </div>
              )}

              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-300">
                  Reason *
                </label>
                <select
                  value={unavailReason}
                  onChange={(e) => setUnavailReason(e.target.value)}
                  className="w-full rounded-xl border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-white focus:border-amber-500 focus:outline-none"
                >
                  {UNAVAILABLE_REASONS.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-300">
                  Remarks {unavailReason === "OTHER" ? "*" : "(Optional)"}
                </label>
                <textarea
                  rows={2}
                  required={unavailReason === "OTHER"}
                  value={unavailRemarks}
                  onChange={(e) => setUnavailRemarks(e.target.value)}
                  placeholder="Optional details for the customer or admin..."
                  className="w-full rounded-xl border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-amber-500 focus:outline-none"
                />
              </div>

              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={markMenuUnavail}
                  onChange={(e) => setMarkMenuUnavail(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-amber-500"
                />
                <span>Also mark this food item Unavailable on the digital menu</span>
              </label>

              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={updatingItemId === unavailTarget.item.id}
                  onClick={() => setUnavailTarget(null)}
                  className="w-1/2 rounded-xl border border-slate-600 py-2.5 text-xs font-bold text-slate-300 hover:bg-slate-700"
                >
                  Back
                </button>
                <button
                  type="submit"
                  disabled={updatingItemId === unavailTarget.item.id}
                  className="w-1/2 rounded-xl bg-amber-500 py-2.5 text-xs font-bold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
                >
                  {updatingItemId === unavailTarget.item.id ? "Reporting..." : "Notify Customer"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
