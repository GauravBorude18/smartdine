import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  ClipboardList,
  IndianRupee,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Utensils,
  Wifi,
  WifiOff,
} from "lucide-react";
import Navbar from "../../components/common/Navbar";
import StatusBadge from "../../components/common/StatusBadge";
import {
  completeTableCleaning,
  createWaiterComplaint,
  createWaiterPaymentInquiry,
  createWaiterServiceRequest,
  fetchWaiterDashboard,
  markOrderServedByWaiter,
  startTableCleaning,
  updateWaiterComplaint,
  updateWaiterServiceRequest,
} from "../../api/waiterApi";
import { useSmartDineSocket } from "../../hooks/useSmartDineSocket";

const TABLE_FILTERS = [
  { key: "ALL", label: "All Tables" },
  { key: "NEW_ORDERS", label: "New Orders" },
  { key: "READY_TO_SERVE", label: "Ready to Serve" },
  { key: "PAYMENT_PENDING", label: "Payment Pending" },
  { key: "COMPLAINTS", label: "Complaints" },
  { key: "CLEANING_REQUIRED", label: "Cleaning Required" },
];

const SERVICE_TYPES = [
  { value: "WATER", label: "Water Request" },
  { value: "EXTRA_FOOD", label: "Extra Food Request" },
  { value: "ADDITIONAL_ITEM", label: "Additional Item Request" },
  { value: "FOOD_QUALITY", label: "Food Quality Complaint" },
  { value: "WRONG_ORDER", label: "Wrong Order Complaint" },
  { value: "ORDER_DELAY", label: "Order Delay Complaint" },
  { value: "GENERAL_ASSISTANCE", label: "General Customer Assistance" },
];

const COMPLAINT_CATEGORIES = [
  { value: "FOOD_QUALITY", label: "Food Quality" },
  { value: "WRONG_ORDER", label: "Wrong Order" },
  { value: "PAYMENT_ISSUE", label: "Payment Issue" },
  { value: "ORDER_DELAY", label: "Order Delay" },
  { value: "CUSTOMER_COMPLAINT", label: "Customer Complaint" },
  { value: "TECHNICAL_ISSUE", label: "Technical Issue" },
  { value: "REFUND_REQUEST", label: "Refund Request" },
  { value: "OTHER", label: "Other" },
];

const PAYMENT_RESPONSES = [
  { value: "CASH_READY", label: "Customer Paying Cash (Notify Admin)" },
  { value: "ONLINE_PAID", label: "Customer Claims Digital Payment Done" },
  { value: "STILL_PENDING", label: "Customer Still Completing Payment" },
  { value: "ISSUE", label: "Payment Issue / Discrepancy (Notify Admin)" },
];

export default function WaiterDashboardPage() {
  const [snapshot, setSnapshot] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [liveToast, setLiveToast] = useState(null);
  const [tableFilter, setTableFilter] = useState("ALL");
  const [activeTab, setActiveTab] = useState("TABLES");
  const [busyKey, setBusyKey] = useState("");

  // Modals
  const [paymentModalTable, setPaymentModalTable] = useState(null);
  const [paymentForm, setPaymentForm] = useState({
    customer_response: "CASH_READY",
    notes: "",
    notify_admin: true,
  });

  const [supportModalTable, setSupportModalTable] = useState(null);
  const [supportForm, setSupportForm] = useState({
    request_type: "WATER",
    order_id: "",
    message: "",
  });

  const [complaintModalTable, setComplaintModalTable] = useState(null);
  const [complaintForm, setComplaintForm] = useState({
    category: "FOOD_QUALITY",
    priority: "MEDIUM",
    order_id: "",
    title: "",
    description: "",
    waiter_notes: "",
    escalate_to_admin: false,
  });

  const loadDashboard = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await fetchWaiterDashboard();
      setSnapshot(data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load Waiter dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
    const timer = setInterval(() => loadDashboard(true), 12000);
    return () => clearInterval(timer);
  }, [loadDashboard]);

  const { connected: wsConnected } = useSmartDineSocket({
    mode: "staff",
    onEvent: (evt) => {
      setLiveToast({
        event: evt.event,
        message: evt.message || "Real-time update received.",
        time: new Date().toLocaleTimeString(),
      });
      loadDashboard(true);
    },
  });

  const summary = snapshot?.summary || {};
  const tables = snapshot?.tables || [];
  const orders = snapshot?.orders || [];
  const serviceRequests = snapshot?.service_requests || [];
  const complaints = snapshot?.complaints || [];
  const paymentInquiries = snapshot?.payment_inquiries || [];

  const readyOrders = useMemo(
    () => orders.filter((o) => o.status === "READY"),
    [orders]
  );

  const filteredTables = useMemo(() => {
    return tables.filter((t) => {
      if (tableFilter === "ALL") return true;
      if (tableFilter === "NEW_ORDERS") {
        return t.active_orders?.some((o) => o.status === "PENDING");
      }
      if (tableFilter === "READY_TO_SERVE") {
        return t.active_orders?.some((o) => o.status === "READY");
      }
      if (tableFilter === "PAYMENT_PENDING") {
        return ["PENDING", "PARTIALLY_PAID", "FAILED"].includes(t.payment_info?.payment_status);
      }
      if (tableFilter === "COMPLAINTS") {
        return (t.open_complaints_count || 0) > 0 || (t.open_requests_count || 0) > 0;
      }
      if (tableFilter === "CLEANING_REQUIRED") {
        return (
          t.status === "WAITING_CLEANING" ||
          t.status === "CLEANING" ||
          t.cleaning_status === "WAITING" ||
          t.ready_for_cleaning
        );
      }
      return true;
    });
  }, [tables, tableFilter]);

  const handleServeOrder = async (orderId) => {
    setBusyKey(`serve-${orderId}`);
    setError("");
    setFeedback("");
    try {
      const res = await markOrderServedByWaiter(orderId);
      setFeedback(res.detail || "Order marked as SERVED.");
      await loadDashboard(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not mark order as SERVED.");
    } finally {
      setBusyKey("");
    }
  };

  const handleStartCleaning = async (tableId) => {
    setBusyKey(`clean-start-${tableId}`);
    setError("");
    setFeedback("");
    try {
      const res = await startTableCleaning(tableId, "Started floor table sanitization.");
      setFeedback(res.detail || "Table cleaning started.");
      await loadDashboard(true);
    } catch (err) {
      const blockers = err.response?.data?.blockers;
      setError(
        blockers?.length
          ? `${err.response?.data?.detail} (${blockers.join(" ")})`
          : err.response?.data?.detail || "Cannot start table cleaning."
      );
    } finally {
      setBusyKey("");
    }
  };

  const handleCompleteCleaning = async (tableId) => {
    setBusyKey(`clean-done-${tableId}`);
    setError("");
    setFeedback("");
    try {
      const res = await completeTableCleaning(tableId, "Table reset and sanitized.");
      setFeedback(res.detail || "Cleaning completed; table is now AVAILABLE.");
      await loadDashboard(true);
    } catch (err) {
      const blockers = err.response?.data?.blockers;
      setError(
        blockers?.length
          ? `${err.response?.data?.detail} (${blockers.join(" ")})`
          : err.response?.data?.detail || "Cannot complete table cleaning."
      );
    } finally {
      setBusyKey("");
    }
  };

  const handleSubmitPaymentInquiry = async (e) => {
    e.preventDefault();
    if (!paymentModalTable) return;
    setBusyKey("payment-inquiry");
    setError("");
    try {
      await createWaiterPaymentInquiry({
        table_id: paymentModalTable.id,
        invoice_id: paymentModalTable.payment_info?.invoice_id || null,
        order_id: paymentModalTable.latest_order?.id || null,
        customer_response: paymentForm.customer_response,
        notes: paymentForm.notes,
        notify_admin: paymentForm.notify_admin,
      });
      setFeedback(
        `Payment check recorded for Table ${paymentModalTable.table_number}. Admin handles verification.`
      );
      setPaymentModalTable(null);
      setPaymentForm({ customer_response: "CASH_READY", notes: "", notify_admin: true });
      await loadDashboard(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to record payment inquiry.");
    } finally {
      setBusyKey("");
    }
  };

  const handleSubmitSupportRequest = async (e) => {
    e.preventDefault();
    if (!supportModalTable) return;
    setBusyKey("support-create");
    setError("");
    try {
      await createWaiterServiceRequest({
        table_id: supportModalTable.id,
        order_id: supportForm.order_id ? Number(supportForm.order_id) : null,
        request_type: supportForm.request_type,
        message: supportForm.message,
      });
      setFeedback(`Support request logged for Table ${supportModalTable.table_number}.`);
      setSupportModalTable(null);
      setSupportForm({ request_type: "WATER", order_id: "", message: "" });
      await loadDashboard(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to create support request.");
    } finally {
      setBusyKey("");
    }
  };

  const handleUpdateServiceRequest = async (reqId, nextStatus) => {
    const notes = window.prompt(`Resolution notes for marking ${nextStatus}:`, "Assisted customer.") ?? "";
    setBusyKey(`req-${reqId}`);
    setError("");
    try {
      await updateWaiterServiceRequest(reqId, { status: nextStatus, resolution_notes: notes });
      setFeedback(`Service request marked ${nextStatus}.`);
      await loadDashboard(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not update service request.");
    } finally {
      setBusyKey("");
    }
  };

  const handleSubmitComplaint = async (e) => {
    e.preventDefault();
    if (!complaintModalTable) return;
    setBusyKey("complaint-create");
    setError("");
    try {
      await createWaiterComplaint({
        table_id: complaintModalTable.id,
        order_id: complaintForm.order_id ? Number(complaintForm.order_id) : null,
        category: complaintForm.category,
        priority: complaintForm.priority,
        title: complaintForm.title,
        description: complaintForm.description,
        waiter_notes: complaintForm.waiter_notes,
        escalate_to_admin: complaintForm.escalate_to_admin,
      });
      setFeedback(
        complaintForm.escalate_to_admin
          ? `Complaint escalated to Admin for Table ${complaintModalTable.table_number}.`
          : `Complaint logged for Table ${complaintModalTable.table_number}.`
      );
      setComplaintModalTable(null);
      setComplaintForm({
        category: "FOOD_QUALITY",
        priority: "MEDIUM",
        order_id: "",
        title: "",
        description: "",
        waiter_notes: "",
        escalate_to_admin: false,
      });
      await loadDashboard(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not log complaint.");
    } finally {
      setBusyKey("");
    }
  };

  const handleWaiterComplaintAction = async (cmp, nextStatus) => {
    const notes =
      window.prompt(
        `Add note before marking ${nextStatus}:`,
        cmp.waiter_notes || ""
      ) ?? cmp.waiter_notes;
    setBusyKey(`cmp-${cmp.id}`);
    setError("");
    try {
      await updateWaiterComplaint(cmp.id, { status: nextStatus, waiter_notes: notes });
      setFeedback(`Complaint ${cmp.complaint_number} updated to ${nextStatus}.`);
      await loadDashboard(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not update complaint.");
    } finally {
      setBusyKey("");
    }
  };

  const kpiCards = [
    { label: "My Assigned Tables", value: summary.assigned_tables ?? 0, tone: "border-slate-200 bg-white" },
    { label: "New Orders", value: summary.new_orders ?? 0, tone: "border-yellow-200 bg-yellow-50/70" },
    { label: "Food Preparing", value: summary.preparing_orders ?? 0, tone: "border-orange-200 bg-orange-50/70" },
    { label: "Ready to Serve", value: summary.ready_to_serve ?? 0, tone: "border-emerald-300 bg-emerald-50" },
    { label: "Served Orders", value: summary.served_orders ?? 0, tone: "border-slate-200 bg-slate-50" },
    { label: "Payment Pending", value: summary.payment_pending ?? 0, tone: "border-rose-200 bg-rose-50/70" },
    { label: "Partially Paid", value: summary.payment_partially_paid ?? 0, tone: "border-amber-200 bg-amber-50/70" },
    { label: "Payment Completed", value: summary.payment_completed ?? 0, tone: "border-emerald-200 bg-emerald-50/60" },
    { label: "Customer Complaints", value: summary.open_complaints ?? 0, tone: "border-orange-200 bg-orange-50/60" },
    { label: "Admin Escalations", value: summary.admin_escalations ?? 0, tone: "border-rose-300 bg-rose-50" },
    { label: "Waiting Cleaning", value: summary.waiting_for_cleaning ?? 0, tone: "border-amber-300 bg-amber-50" },
    { label: "Cleaning Completed", value: summary.cleaning_completed ?? 0, tone: "border-cyan-200 bg-cyan-50/70" },
  ];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <Navbar title="Waiter Service Dashboard" />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {/* Header Bar */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Waiter Table & Service Console</h1>
            <p className="text-sm text-slate-500">
              Deliver READY dishes, resolve table support requests, verify payment status, escalate issues & clean released tables.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                wsConnected
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : "border-amber-200 bg-amber-50 text-amber-800"
              }`}
            >
              {wsConnected ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
              {wsConnected ? "Live WebSocket Connected" : "Auto-Sync Polling Active"}
            </span>
            <button
              type="button"
              onClick={() => loadDashboard()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        {/* Live Toast & Feedback */}
        {liveToast && (
          <div className="flex items-center justify-between gap-3 rounded-xl border border-teal-200 bg-teal-50 px-4 py-3 text-sm text-teal-900 shadow-sm">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 shrink-0 text-teal-700" />
              <span>
                <strong>Live Alert ({liveToast.time}):</strong> {liveToast.message}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setLiveToast(null)}
              className="text-xs font-semibold text-teal-700 underline"
            >
              Dismiss
            </button>
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </div>
        )}
        {feedback && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
            {feedback}
          </div>
        )}

        {!loading && snapshot && tables.length === 0 && (
          <div className="flex items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3.5 text-sm text-amber-950 shadow-sm">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
            <div>
              <p className="font-bold">No Tables Assigned to Your Account Yet</p>
              <p className="mt-0.5 text-xs text-amber-900">
                Waiters receive orders, live READY alerts, support requests, and cleaning tasks only for
                tables assigned to them. Please ask Admin to assign your tables under{" "}
                <strong>Admin &rarr; Tables &amp; QR</strong> or{" "}
                <strong>Admin &rarr; Waiter &amp; Service &rarr; Tables &amp; Waiters</strong>.
              </p>
            </div>
          </div>
        )}

        {/* KPI Metrics Grid */}
        <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {kpiCards.map((card) => (
            <div key={card.label} className={`rounded-xl border p-3.5 shadow-sm ${card.tone}`}>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                {card.label}
              </p>
              <p className="mt-1 text-2xl font-bold text-slate-900">{card.value}</p>
            </div>
          ))}
        </section>

        {/* Immediate Ready-to-Serve Dispatch Strip */}
        {readyOrders.length > 0 && (
          <section className="rounded-2xl border-2 border-emerald-300 bg-emerald-50/70 p-4 shadow-sm">
            <div className="mb-3 flex items-center gap-2">
              <Utensils className="h-5 w-5 text-emerald-700" />
              <h2 className="text-base font-bold text-emerald-950">
                Ready to Serve ({readyOrders.length})
              </h2>
            </div>
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
              {readyOrders.map((order) => (
                <div
                  key={order.id}
                  className="flex flex-col justify-between rounded-xl border border-emerald-200 bg-white p-4 shadow-sm"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-bold text-slate-900">
                        Table {order.table_number} • {order.order_number}
                      </span>
                      <StatusBadge value={order.status} />
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      Guest: <span className="font-medium text-slate-700">{order.customer_name}</span>
                    </p>
                    <ul className="mt-2 space-y-1 border-t border-slate-100 pt-2 text-xs text-slate-700">
                      {(order.items || []).map((it) => (
                        <li key={it.id} className="flex items-center justify-between">
                          <span>
                            {it.quantity}× {it.item_name_snapshot}
                          </span>
                          <StatusBadge value={it.item_status} />
                        </li>
                      ))}
                    </ul>
                  </div>
                  <button
                    type="button"
                    disabled={busyKey === `serve-${order.id}`}
                    onClick={() => handleServeOrder(order.id)}
                    className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-60"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    {busyKey === `serve-${order.id}` ? "Marking..." : "MARK AS SERVED"}
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Section Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
          {[
            { id: "TABLES", label: `Assigned Tables (${tables.length})` },
            { id: "REQUESTS", label: `Support Requests (${serviceRequests.length})` },
            { id: "COMPLAINTS", label: `Complaints & Escalations (${complaints.length})` },
            { id: "INQUIRIES", label: `Payment Inquiries (${paymentInquiries.length})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                activeTab === tab.id
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {loading && !snapshot ? (
          <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading assigned tables and service tasks...
          </div>
        ) : (
          <>
            {/* TAB 1: ASSIGNED TABLE CARDS */}
            {activeTab === "TABLES" && (
              <section className="space-y-4">
                <div className="flex flex-wrap gap-2">
                  {TABLE_FILTERS.map((f) => (
                    <button
                      key={f.key}
                      type="button"
                      onClick={() => setTableFilter(f.key)}
                      className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                        tableFilter === f.key
                          ? "border-teal-600 bg-teal-600 text-white"
                          : "border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>

                {filteredTables.length === 0 ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                    No assigned tables match the selected filter.
                  </div>
                ) : (
                  <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                    {filteredTables.map((table) => {
                      const pInfo = table.payment_info || {};
                      return (
                        <div
                          key={table.id}
                          className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
                        >
                          <div className="space-y-3">
                            <div className="flex items-start justify-between gap-2">
                              <div>
                                <h3 className="text-lg font-bold text-slate-900">
                                  Table {table.table_number}
                                </h3>
                                <p className="text-xs text-slate-500">
                                  Guest:{" "}
                                  <span className="font-semibold text-slate-700">
                                    {table.customer_name || "No active diner"}
                                  </span>
                                </p>
                              </div>
                              <div className="flex flex-col items-end gap-1">
                                <StatusBadge value={table.status} />
                                <span className="text-[11px] font-medium text-slate-500">
                                  Cleaning: {table.cleaning_status}
                                </span>
                              </div>
                            </div>

                            {/* Latest Order */}
                            {table.latest_order ? (
                              <div className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-semibold text-slate-800">
                                    Order #{table.latest_order.order_number}
                                  </span>
                                  <StatusBadge value={table.latest_order.status} />
                                </div>
                                {table.active_orders?.some((o) => o.status === "READY") && (
                                  <div className="mt-2 space-y-1.5">
                                    {table.active_orders
                                      .filter((o) => o.status === "READY")
                                      .map((ro) => (
                                        <button
                                          key={ro.id}
                                          type="button"
                                          disabled={busyKey === `serve-${ro.id}`}
                                          onClick={() => handleServeOrder(ro.id)}
                                          className="w-full rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700"
                                        >
                                          MARK {ro.order_number} AS SERVED
                                        </button>
                                      ))}
                                  </div>
                                )}
                              </div>
                            ) : (
                              <div className="rounded-xl border border-dashed border-slate-200 p-3 text-xs text-slate-400">
                                No active orders on this table.
                              </div>
                            )}

                            {/* Payment Summary */}
                            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs space-y-1">
                              <div className="flex items-center justify-between">
                                <span className="font-semibold text-slate-700">
                                  {pInfo.bill_number ? `Bill ${pInfo.bill_number}` : "Billing Status"}
                                </span>
                                <StatusBadge value={pInfo.payment_status || "NONE"} />
                              </div>
                              <div className="grid grid-cols-2 gap-x-2 gap-y-0.5 text-slate-600">
                                <span>Total: ₹{pInfo.total_bill || "0.00"}</span>
                                <span>Discount: ₹{pInfo.discount || "0.00"}</span>
                                <span>GST: ₹{pInfo.gst || "0.00"}</span>
                                <span>Paid: ₹{pInfo.paid_amount || "0.00"}</span>
                              </div>
                              <div className="flex items-center justify-between border-t border-slate-200 pt-1 font-bold text-slate-900">
                                <span>Remaining Due</span>
                                <span>₹{pInfo.remaining_amount || "0.00"}</span>
                              </div>
                              {pInfo.gateway_status && pInfo.gateway_status !== "NONE" && (
                                <p className="text-[11px] text-slate-500">
                                  Gateway: <span className="font-mono">{pInfo.gateway_status}</span>
                                </p>
                              )}
                            </div>

                            {/* Requests & Complaints badges */}
                            <div className="flex flex-wrap gap-2 text-xs">
                              <span className="rounded-md bg-slate-100 px-2 py-1 font-medium text-slate-700">
                                Requests: {table.open_requests_count || 0} open
                              </span>
                              <span
                                className={`rounded-md px-2 py-1 font-medium ${
                                  table.open_complaints_count
                                    ? "bg-rose-100 text-rose-800"
                                    : "bg-slate-100 text-slate-700"
                                }`}
                              >
                                Complaints: {table.open_complaints_count || 0} open
                              </span>
                            </div>

                            {/* Cleaning Blockers Warning */}
                            {table.cleaning_blockers?.length > 0 && (
                              <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-900">
                                <p className="font-semibold flex items-center gap-1">
                                  <AlertTriangle className="h-3.5 w-3.5" />
                                  Release / Cleaning Blocked:
                                </p>
                                <ul className="mt-1 list-disc pl-4 space-y-0.5">
                                  {table.cleaning_blockers.map((b, idx) => (
                                    <li key={idx}>{b}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                          </div>

                          {/* Card Actions */}
                          <div className="mt-4 grid grid-cols-2 gap-2 border-t border-slate-100 pt-3">
                            <button
                              type="button"
                              onClick={() => setPaymentModalTable(table)}
                              className="inline-flex items-center justify-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-2 text-xs font-semibold text-indigo-800 hover:bg-indigo-100"
                            >
                              <IndianRupee className="h-3.5 w-3.5" />
                              Payment Check
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                setSupportModalTable(table)
                              }
                              className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                            >
                              <ClipboardList className="h-3.5 w-3.5" />
                              Log Support
                            </button>
                            <button
                              type="button"
                              onClick={() => setComplaintModalTable(table)}
                              className="inline-flex items-center justify-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-2 text-xs font-semibold text-rose-800 hover:bg-rose-100"
                            >
                              <ShieldAlert className="h-3.5 w-3.5" />
                              Complaint / Escalate
                            </button>
                            {table.status === "CLEANING" ? (
                              <button
                                type="button"
                                disabled={busyKey === `clean-done-${table.id}`}
                                onClick={() => handleCompleteCleaning(table.id)}
                                className="inline-flex items-center justify-center gap-1 rounded-lg bg-cyan-600 px-2.5 py-2 text-xs font-bold text-white hover:bg-cyan-700 disabled:opacity-60"
                              >
                                <Sparkles className="h-3.5 w-3.5" />
                                CLEANING COMPLETED
                              </button>
                            ) : (
                              <button
                                type="button"
                                disabled={
                                  !table.ready_for_cleaning || busyKey === `clean-start-${table.id}`
                                }
                                onClick={() => handleStartCleaning(table.id)}
                                className="inline-flex items-center justify-center gap-1 rounded-lg bg-slate-900 px-2.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600"
                              >
                                <Sparkles className="h-3.5 w-3.5" />
                                Start Cleaning
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
            )}

            {/* TAB 2: SUPPORT REQUESTS */}
            {activeTab === "REQUESTS" && (
              <section className="space-y-3">
                {serviceRequests.length === 0 ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                    No customer service requests logged yet.
                  </div>
                ) : (
                  serviceRequests.map((req) => (
                    <div
                      key={req.id}
                      className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-slate-900">Table {req.table_number}</span>
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">
                            {req.request_type_label}
                          </span>
                          <StatusBadge value={req.status} />
                          {req.order_number && (
                            <span className="text-xs text-slate-500">Order {req.order_number}</span>
                          )}
                        </div>
                        <p className="text-sm text-slate-700">
                          {req.customer_name}: {req.message || "Requested assistance at table."}
                        </p>
                        {req.resolution_notes && (
                          <p className="text-xs text-emerald-700">Resolution: {req.resolution_notes}</p>
                        )}
                      </div>
                      {req.status !== "RESOLVED" && (
                        <div className="flex gap-2">
                          {req.status === "OPEN" && (
                            <button
                              type="button"
                              disabled={busyKey === `req-${req.id}`}
                              onClick={() => handleUpdateServiceRequest(req.id, "IN_PROGRESS")}
                              className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-800 hover:bg-sky-100"
                            >
                              Mark In Progress
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busyKey === `req-${req.id}`}
                            onClick={() => handleUpdateServiceRequest(req.id, "RESOLVED")}
                            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                          >
                            Mark Resolved
                          </button>
                        </div>
                      )}
                    </div>
                  ))
                )}
              </section>
            )}

            {/* TAB 3: COMPLAINTS & ADMIN ESCALATIONS */}
            {activeTab === "COMPLAINTS" && (
              <section className="space-y-3">
                {complaints.length === 0 ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                    No complaints recorded on your assigned tables.
                  </div>
                ) : (
                  complaints.map((cmp) => (
                    <div
                      key={cmp.id}
                      className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-bold text-slate-500">
                            {cmp.complaint_number}
                          </span>
                          <span className="font-bold text-slate-900">Table {cmp.table_number}</span>
                          <StatusBadge value={cmp.priority} />
                          <StatusBadge value={cmp.status} />
                          {cmp.resolution_action && cmp.resolution_action !== "NONE" && (
                            <StatusBadge value={cmp.resolution_action} />
                          )}
                        </div>
                        <span className="text-xs text-slate-400">
                          {new Date(cmp.created_at).toLocaleString()}
                        </span>
                      </div>
                      <h4 className="font-semibold text-slate-900">{cmp.title}</h4>
                      <p className="text-sm text-slate-600">{cmp.description}</p>
                      {cmp.admin_instructions && (
                        <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-2.5 text-xs text-indigo-900">
                          <strong>Admin Instructions:</strong> {cmp.admin_instructions}
                        </div>
                      )}
                      {cmp.status !== "RESOLVED" && (
                        <div className="flex flex-wrap gap-2 pt-1">
                          {cmp.status !== "ESCALATED" && (
                            <button
                              type="button"
                              disabled={busyKey === `cmp-${cmp.id}`}
                              onClick={() => handleWaiterComplaintAction(cmp, "ESCALATED")}
                              className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
                            >
                              Escalate to Admin
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busyKey === `cmp-${cmp.id}`}
                            onClick={() => handleWaiterComplaintAction(cmp, "RESOLVED")}
                            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                          >
                            Resolve Minor Issue
                          </button>
                        </div>
                      )}
                    </div>
                  ))
                )}
              </section>
            )}

            {/* TAB 4: PAYMENT INQUIRIES */}
            {activeTab === "INQUIRIES" && (
              <section className="space-y-3">
                {paymentInquiries.length === 0 ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                    No payment inquiries recorded yet.
                  </div>
                ) : (
                  paymentInquiries.map((inq) => (
                    <div
                      key={inq.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-slate-900">Table {inq.table_number}</span>
                          {inq.invoice_number && (
                            <span className="font-mono text-xs text-slate-600">
                              {inq.invoice_number}
                            </span>
                          )}
                          <StatusBadge value={inq.customer_response} />
                        </div>
                        <p className="text-xs text-slate-600">
                          Gateway Snapshot: <span className="font-mono">{inq.gateway_status_snapshot}</span>
                        </p>
                        {inq.notes && <p className="text-sm text-slate-700">{inq.notes}</p>}
                      </div>
                      <div className="text-right text-xs text-slate-500">
                        {inq.admin_reviewed_at ? (
                          <span className="font-semibold text-emerald-700">
                            Reviewed by {inq.admin_reviewed_by_name}
                          </span>
                        ) : inq.notified_admin ? (
                          <span className="font-semibold text-amber-700">Admin Notified</span>
                        ) : (
                          <span>Logged</span>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </section>
            )}
          </>
        )}
      </main>

      {/* MODAL: PAYMENT INQUIRY */}
      {paymentModalTable && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <form
            onSubmit={handleSubmitPaymentInquiry}
            className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4"
          >
            <h2 className="text-lg font-bold text-slate-900">
              Payment Check • Table {paymentModalTable.table_number}
            </h2>
            <p className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
              Waiters can verify customer payment status and alert Admin. Only Admin confirms and marks bills PAID.
            </p>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Customer Response
              </label>
              <select
                value={paymentForm.customer_response}
                onChange={(e) =>
                  setPaymentForm((f) => ({ ...f, customer_response: e.target.value }))
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {PAYMENT_RESPONSES.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Notes</label>
              <textarea
                rows={3}
                value={paymentForm.notes}
                onChange={(e) => setPaymentForm((f) => ({ ...f, notes: e.target.value }))}
                placeholder="e.g., Customer paying ₹850 in cash at table."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={paymentForm.notify_admin}
                onChange={(e) =>
                  setPaymentForm((f) => ({ ...f, notify_admin: e.target.checked }))
                }
              />
              Notify Admin immediately for confirmation
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setPaymentModalTable(null)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyKey === "payment-inquiry"}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Save Payment Inquiry
              </button>
            </div>
          </form>
        </div>
      )}

      {/* MODAL: LOG CUSTOMER SUPPORT */}
      {supportModalTable && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <form
            onSubmit={handleSubmitSupportRequest}
            className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4"
          >
            <h2 className="text-lg font-bold text-slate-900">
              Customer Support • Table {supportModalTable.table_number}
            </h2>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Request Type</label>
              <select
                value={supportForm.request_type}
                onChange={(e) => setSupportForm((f) => ({ ...f, request_type: e.target.value }))}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {SERVICE_TYPES.map((st) => (
                  <option key={st.value} value={st.value}>
                    {st.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Details / Notes</label>
              <textarea
                rows={3}
                value={supportForm.message}
                onChange={(e) => setSupportForm((f) => ({ ...f, message: e.target.value }))}
                placeholder="Water request, extra roti, assistance..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setSupportModalTable(null)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyKey === "support-create"}
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Log Request
              </button>
            </div>
          </form>
        </div>
      )}

      {/* MODAL: COMPLAINT / ESCALATE */}
      {complaintModalTable && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <form
            onSubmit={handleSubmitComplaint}
            className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl space-y-3"
          >
            <h2 className="text-lg font-bold text-slate-900">
              Raise Complaint • Table {complaintModalTable.table_number}
            </h2>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Category</label>
                <select
                  value={complaintForm.category}
                  onChange={(e) => setComplaintForm((f) => ({ ...f, category: e.target.value }))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  {COMPLAINT_CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Priority</label>
                <select
                  value={complaintForm.priority}
                  onChange={(e) => setComplaintForm((f) => ({ ...f, priority: e.target.value }))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="LOW">Low</option>
                  <option value="MEDIUM">Medium</option>
                  <option value="HIGH">High</option>
                  <option value="CRITICAL">Critical</option>
                </select>
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Title</label>
              <input
                type="text"
                required
                value={complaintForm.title}
                onChange={(e) => setComplaintForm((f) => ({ ...f, title: e.target.value }))}
                placeholder="Brief summary of the issue"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Description</label>
              <textarea
                rows={3}
                required
                value={complaintForm.description}
                onChange={(e) => setComplaintForm((f) => ({ ...f, description: e.target.value }))}
                placeholder="Detailed customer issue & order context"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <label className="flex items-center gap-2 text-xs font-semibold text-rose-700">
              <input
                type="checkbox"
                checked={complaintForm.escalate_to_admin}
                onChange={(e) =>
                  setComplaintForm((f) => ({ ...f, escalate_to_admin: e.target.checked }))
                }
              />
              Escalate immediately to Admin (Major issue / Refund / Replacement approval)
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setComplaintModalTable(null)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyKey === "complaint-create"}
                className="rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700"
              >
                Submit Complaint
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
