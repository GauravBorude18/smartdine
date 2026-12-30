import {
  AlertTriangle,
  ArrowRightLeft,
  CheckCircle2,
  ClipboardList,
  Phone,
  RefreshCw,
  Search,
  User,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  acknowledgeAdminItemResolution,
  fetchAdminItemResolutions,
  fetchAdminOrders,
} from "../../api/ordersAdminApi";
import Loader from "../../components/common/Loader";
import Navbar from "../../components/common/Navbar";
import StatusBadge from "../../components/common/StatusBadge";
import { useSmartDineSocket } from "../../hooks/useSmartDineSocket";
import { formatCurrency } from "../../utils/formatCurrency";

const STATUS_OPTIONS = [
  "ALL",
  "PENDING",
  "ACCEPTED",
  "PREPARING",
  "READY",
  "SERVED",
  "REJECTED",
  "CANCELLED",
];

export default function AdminOrdersPage() {
  const [orders, setOrders] = useState([]);
  const [resolutions, setResolutions] = useState([]);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [settlingId, setSettlingId] = useState(null);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  const loadOrders = async (showSpinner = false) => {
    if (showSpinner) setLoading(true);
    try {
      const [data, resData] = await Promise.all([
        fetchAdminOrders({
          ...(statusFilter !== "ALL" ? { status: statusFilter } : {}),
          ...(search.trim() ? { search: search.trim() } : {}),
        }),
        fetchAdminItemResolutions({
          ...(search.trim() ? { search: search.trim() } : {}),
        }),
      ]);
      setOrders(Array.isArray(data) ? data : []);
      setResolutions(Array.isArray(resData) ? resData : []);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to load restaurant orders.");
    } finally {
      setLoading(false);
    }
  };

  const handleSettleAdjustment = async (resolution) => {
    if (settlingId === resolution.id) return;
    setSettlingId(resolution.id);
    setError("");
    setFeedback("");
    try {
      await acknowledgeAdminItemResolution(resolution.id, {
        process_invoice_refund: Boolean(resolution.invoice_id),
        notes: `Verified refund/adjustment settled for ${resolution.original_item_name}`,
      });
      setFeedback(
        `Adjustment of ${formatCurrency(resolution.adjustment_amount)} on ${resolution.order_number} marked SETTLED.`
      );
      await loadOrders(false);
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to settle item refund adjustment.");
    } finally {
      setSettlingId(null);
    }
  };

  useEffect(() => {
    loadOrders(true);
    const interval = setInterval(() => loadOrders(false), 8000);
    return () => clearInterval(interval);
  }, [statusFilter]);

  useEffect(() => {
    const timer = setTimeout(() => loadOrders(false), 250);
    return () => clearTimeout(timer);
  }, [search]);

  useSmartDineSocket({
    mode: "staff",
    onEvent: () => loadOrders(false),
  });

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar title="Admin Orders Monitor" />
      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center gap-3">
            <ClipboardList className="h-6 w-6 text-brand-600" />
            <div>
              <h2 className="text-base font-bold text-slate-900">All Restaurant Orders</h2>
              <p className="text-xs text-slate-500">
                Real-time monitoring across PENDING, kitchen prep, served, rejected, and cancelled orders
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => loadOrders(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-[240px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search order #, table #, customer name or mobile..."
              className="w-full rounded-xl border border-slate-300 bg-white py-2 pl-9 pr-3 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 focus:border-brand-500 focus:outline-none"
          >
            {STATUS_OPTIONS.map((st) => (
              <option key={st} value={st}>
                {st === "ALL" ? "All Statuses" : st}
              </option>
            ))}
          </select>
        </div>

        {feedback && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            <span>{feedback}</span>
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
            {error}
          </div>
        )}

        {resolutions.length > 0 && (
          <section className="rounded-xl border border-amber-200 bg-white p-4 shadow-sm">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-5 w-5 text-amber-600" />
                <div>
                  <h3 className="text-sm font-bold text-slate-900">
                    Unavailable Item Reports, Replacements &amp; Refund Adjustments ({resolutions.length})
                  </h3>
                  <p className="text-xs text-slate-500">
                    Audit log of kitchen item flags, customer Cancel/Replace decisions, and pending refunds
                  </p>
                </div>
              </div>
              {resolutions.some((r) => r.adjustment_status === "REFUND_PENDING") && (
                <span className="rounded-full bg-rose-100 px-3 py-1 text-xs font-bold text-rose-800">
                  {resolutions.filter((r) => r.adjustment_status === "REFUND_PENDING").length} Refund(s) Pending Review
                </span>
              )}
            </div>

            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-xs">
                <thead className="bg-slate-50 text-left font-bold uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Order / Table</th>
                    <th className="px-3 py-2">Unavailable Item &amp; Reason</th>
                    <th className="px-3 py-2">Kitchen Staff</th>
                    <th className="px-3 py-2">Customer Decision</th>
                    <th className="px-3 py-2 text-right">Price Diff</th>
                    <th className="px-3 py-2">Adjustment / Refund</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {resolutions.slice(0, 15).map((r) => (
                    <tr key={r.id} className="hover:bg-slate-50">
                      <td className="px-3 py-2.5">
                        <p className="font-mono font-bold text-slate-900">{r.order_number}</p>
                        <p className="text-slate-500">Table {r.table_number}</p>
                      </td>
                      <td className="px-3 py-2.5">
                        <p className="font-semibold text-slate-900">
                          {r.original_quantity}x {r.original_item_name} ({formatCurrency(r.original_line_total)})
                        </p>
                        <p className="text-amber-800">
                          {r.reason_label}
                          {r.remarks ? ` — ${r.remarks}` : ""}
                        </p>
                      </td>
                      <td className="px-3 py-2.5 text-slate-700">
                        <p>{r.reported_by_name || "Kitchen Staff"}</p>
                        <p className="text-[11px] text-slate-400">
                          {new Date(r.reported_at).toLocaleTimeString()}
                        </p>
                      </td>
                      <td className="px-3 py-2.5">
                        <StatusBadge value={r.decision} />
                        {r.decision === "REPLACED" && r.replacement_item_name && (
                          <p className="mt-1 font-medium text-indigo-700">
                            → {r.replacement_quantity}x {r.replacement_item_name} (
                            {formatCurrency(r.replacement_line_total)})
                          </p>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right font-semibold">
                        <span
                          className={
                            Number(r.price_difference) > 0
                              ? "text-amber-700"
                              : Number(r.price_difference) < 0
                                ? "text-emerald-700"
                                : "text-slate-600"
                          }
                        >
                          {Number(r.price_difference) > 0
                            ? `+${formatCurrency(r.price_difference)}`
                            : formatCurrency(r.price_difference)}
                        </span>
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge value={r.adjustment_status} />
                          {Number(r.adjustment_amount) > 0 && (
                            <span className="font-bold text-slate-800">
                              {formatCurrency(r.adjustment_amount)}
                            </span>
                          )}
                          {r.adjustment_status === "REFUND_PENDING" && (
                            <button
                              type="button"
                              disabled={settlingId === r.id}
                              onClick={() => handleSettleAdjustment(r)}
                              className="rounded-lg bg-rose-600 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-rose-700 disabled:opacity-60"
                            >
                              {settlingId === r.id ? "Settling..." : "Process / Settle Refund"}
                            </button>
                          )}
                        </div>
                        {r.adjustment_notes && (
                          <p className="mt-0.5 text-[11px] text-slate-500">{r.adjustment_notes}</p>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {loading ? (
          <Loader label="Loading all orders..." />
        ) : orders.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
            No matching orders found.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {orders.map((order) => (
              <div
                key={order.id}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2 border-b border-slate-100 pb-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-brand-50 px-2 py-0.5 text-xs font-bold text-brand-700">
                          Table {order.table_number}
                        </span>
                        <span className="font-mono text-xs text-slate-500">
                          {order.order_number}
                        </span>
                      </div>
                      <p className="mt-1.5 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                        <User className="h-3.5 w-3.5 text-slate-400" />
                        {order.customer_name || "Guest"}
                      </p>
                      {order.customer_mobile && (
                        <p className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500">
                          <Phone className="h-3 w-3 text-slate-400" />
                          {order.customer_mobile}
                        </p>
                      )}
                    </div>
                    <StatusBadge value={order.status} />
                  </div>

                  <ul className="divide-y divide-slate-100 text-xs">
                    {order.items.map((item) => (
                      <li key={item.id} className="flex justify-between gap-2 py-1.5">
                        <span className="text-slate-700">
                          <span
                            className={
                              ["CANCELLED", "REPLACED"].includes(item.item_status)
                                ? "line-through opacity-60"
                                : ""
                            }
                          >
                            <strong>{item.quantity}x</strong> {item.item_name_snapshot}
                          </span>
                          {item.is_replacement && (
                            <span className="ml-1.5 inline-flex items-center gap-0.5 rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700">
                              <ArrowRightLeft className="h-2.5 w-2.5" />
                              Replaced
                            </span>
                          )}
                          {item.item_status && item.item_status !== "ACTIVE" && (
                            <span className="ml-1.5 inline-block">
                              <StatusBadge value={item.item_status} />
                            </span>
                          )}
                          {item.item_status === "UNAVAILABLE" && item.unavailable_reason_label && (
                            <span className="block text-[11px] text-amber-700">
                              Reason: {item.unavailable_reason_label}
                              {item.reported_unavailable_by_name
                                ? ` (By ${item.reported_unavailable_by_name})`
                                : ""}
                            </span>
                          )}
                          {item.special_instructions && (
                            <span className="block text-[11px] text-slate-400">
                              Note: {item.special_instructions}
                            </span>
                          )}
                        </span>
                        <span
                          className={`font-semibold ${
                            ["CANCELLED", "REPLACED"].includes(item.item_status)
                              ? "text-slate-400 line-through"
                              : "text-slate-900"
                          }`}
                        >
                          {formatCurrency(item.line_total)}
                        </span>
                      </li>
                    ))}
                  </ul>

                  {order.notes && (
                    <p className="rounded-lg bg-slate-50 px-2.5 py-1.5 text-xs text-slate-600">
                      <strong>Notes:</strong> {order.notes}
                    </p>
                  )}

                  {order.accepted_by_name && (
                    <p className="text-[11px] text-blue-700">
                      Accepted by {order.accepted_by_name}
                      {order.accepted_at
                        ? ` at ${new Date(order.accepted_at).toLocaleTimeString()}`
                        : ""}
                    </p>
                  )}

                  {order.status === "REJECTED" && (
                    <div className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-2 text-xs text-rose-800">
                      <strong>Rejected:</strong> {order.rejection_reason}
                      {order.rejected_by_name ? ` • By ${order.rejected_by_name}` : ""}
                    </div>
                  )}
                </div>

                <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2.5 text-xs text-slate-500">
                  <span>{new Date(order.created_at).toLocaleString()}</span>
                  <strong className="text-sm text-slate-900">
                    {formatCurrency(order.net_amount)}
                  </strong>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
