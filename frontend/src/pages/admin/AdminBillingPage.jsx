import {
  AlertTriangle,
  Banknote,
  CheckCircle2,
  Clock,
  FileText,
  Printer,
  Receipt,
  RefreshCw,
  Search,
  Settings,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  fetchAdminInvoices,
  fetchPaymentAlerts,
  fetchRestaurantSettings,
  openAuthenticatedInvoicePdf,
  recordAdminPayment,
  updateRestaurantSettings,
} from "../../api/billingApi";
import Loader from "../../components/common/Loader";
import Navbar from "../../components/common/Navbar";
import StatusBadge from "../../components/common/StatusBadge";
import { formatCurrency } from "../../utils/formatCurrency";

const FILTERS = [
  { key: "ALL", label: "All Bills" },
  { key: "PENDING", label: "Payment Pending" },
  { key: "PARTIALLY_PAID", label: "Partially Paid" },
  { key: "PAID", label: "Paid" },
  { key: "FAILED", label: "Failed" },
  { key: "OUTSTANDING", label: "Outstanding History" },
];

function extractError(err) {
  const data = err?.response?.data;
  if (!data) return "Request failed. Please try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  if (data.amount) return [].concat(data.amount)[0];
  return JSON.stringify(data);
}

export default function AdminBillingPage() {
  const [invoices, setInvoices] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [filterStatus, setFilterStatus] = useState("ALL");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Payment modal
  const [payInvoice, setPayInvoice] = useState(null);
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState("CASH");
  const [payRef, setPayRef] = useState("");
  const [payRemarks, setPayRemarks] = useState("");
  const [recording, setRecording] = useState(false);

  // Invoice detail & print modal
  const [viewInvoice, setViewInvoice] = useState(null);

  // GST settings modal
  const [showSettings, setShowSettings] = useState(false);
  const [gstSettings, setGstSettings] = useState(null);
  const [savingSettings, setSavingSettings] = useState(false);

  const loadData = async (showSpinner = false) => {
    if (showSpinner) setLoading(true);
    try {
      const [invData, alertData] = await Promise.all([
        fetchAdminInvoices({
          ...(filterStatus !== "ALL" ? { payment_status: filterStatus } : {}),
          ...(search.trim() ? { search: search.trim() } : {}),
        }),
        fetchPaymentAlerts(),
      ]);
      setInvoices(Array.isArray(invData) ? invData : []);
      setAlerts(alertData?.alerts || []);
      setError("");
    } catch (err) {
      setError(extractError(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData(true);
    const interval = setInterval(() => loadData(false), 10000);
    return () => clearInterval(interval);
  }, [filterStatus]);

  useEffect(() => {
    const t = setTimeout(() => loadData(false), 250);
    return () => clearTimeout(t);
  }, [search]);

  const openPayModal = (inv) => {
    setPayInvoice(inv);
    setPayAmount(String(inv.outstanding_amount));
    setPayMethod("CASH");
    setPayRef("");
    setPayRemarks("");
    setError("");
    setSuccess("");
  };

  const handleRecordPayment = async (e) => {
    e.preventDefault();
    if (!payInvoice || recording) return;
    setRecording(true);
    setError("");
    try {
      const updated = await recordAdminPayment(payInvoice.id, {
        amount: payAmount,
        payment_method: payMethod,
        transaction_reference: payRef.trim(),
        remarks: payRemarks.trim(),
      });
      setPayInvoice(null);
      setSuccess(
        `Payment recorded for ${updated.invoice_number}. Status: ${updated.payment_status} (${updated.bill_status}).`
      );
      await loadData(false);
    } catch (err) {
      setError(extractError(err));
    } finally {
      setRecording(false);
    }
  };

  const openSettingsModal = async () => {
    try {
      const data = await fetchRestaurantSettings();
      setGstSettings(data);
      setShowSettings(true);
    } catch (err) {
      setError(extractError(err));
    }
  };

  const handleSaveSettings = async (e) => {
    e.preventDefault();
    if (!gstSettings) return;
    setSavingSettings(true);
    setError("");
    try {
      const updated = await updateRestaurantSettings(gstSettings);
      setGstSettings(updated);
      setShowSettings(false);
      setSuccess("Restaurant GST & billing settings updated.");
    } catch (err) {
      setError(extractError(err));
    } finally {
      setSavingSettings(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar title="Billing, GST & Payments" />

      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <div className="no-print flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center gap-3">
            <Receipt className="h-6 w-6 text-brand-600" />
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Admin Payment Monitoring &amp; GST Billing
              </h2>
              <p className="text-xs text-slate-500">
                Track unpaid/partial balances, record cash/counter payments, and generate A4 &amp; 80mm GST invoices
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={openSettingsModal}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <Settings className="h-3.5 w-3.5" />
              GST Settings
            </button>
            <button
              type="button"
              onClick={() => loadData(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-2 text-xs font-semibold text-white hover:bg-brand-700"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        {/* Unpaid Payment Pending Alerts */}
        {alerts.length > 0 && (
          <section className="no-print rounded-xl border border-amber-300 bg-amber-50 p-4 shadow-sm">
            <div className="flex items-center gap-2 text-amber-900">
              <AlertTriangle className="h-5 w-5 text-amber-600" />
              <h3 className="text-sm font-bold">
                Payment Pending Alerts ({alerts.length} Open Bill{alerts.length === 1 ? "" : "s"})
              </h3>
            </div>
            <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {alerts.map((a) => (
                <div
                  key={a.invoice_id}
                  className="rounded-lg border border-amber-200 bg-white p-3 text-xs"
                >
                  <div className="flex items-center justify-between font-bold text-slate-900">
                    <span>
                      Table {a.table_number} • {a.invoice_number}
                    </span>
                    <span className="text-rose-700">
                      Due {formatCurrency(a.outstanding_amount)}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">
                    {a.customer_name || "Guest"}{" "}
                    {a.customer_mobile ? `(${a.customer_mobile})` : ""}
                  </p>
                  <p className="mt-1 text-slate-500">
                    Total: {formatCurrency(a.grand_total)} | Paid: {formatCurrency(a.paid_amount)} •{" "}
                    <Clock className="inline h-3 w-3" /> {a.elapsed_minutes}m elapsed
                    {a.reminder_stage > 0 ? ` • Reminder #${a.reminder_stage}` : ""}
                  </p>
                </div>
              ))}
            </div>
          </section>
        )}

        {success && (
          <div className="no-print flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            <span>{success}</span>
          </div>
        )}

        {error && !payInvoice && !showSettings && (
          <div className="no-print rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
            {error}
          </div>
        )}

        {/* Filters & Search */}
        <div className="no-print flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                onClick={() => setFilterStatus(f.key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  filterStatus === f.key
                    ? "bg-brand-600 text-white"
                    : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div className="relative min-w-[240px]">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search table, invoice #, customer..."
              className="w-full rounded-xl border border-slate-300 bg-white py-2 pl-9 pr-3 text-xs focus:border-brand-500 focus:outline-none"
            />
          </div>
        </div>

        {/* Bills Table */}
        {loading ? (
          <Loader label="Loading invoices & payment records..." />
        ) : invoices.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
            No bills match the current filter.
          </div>
        ) : (
          <div className="no-print overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 uppercase text-slate-500">
                  <th className="px-4 py-3">Table / Invoice</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3">Orders &amp; Kitchen</th>
                  <th className="px-4 py-3">Payment / Bill Status</th>
                  <th className="px-4 py-3 text-right">Total</th>
                  <th className="px-4 py-3 text-right">Paid</th>
                  <th className="px-4 py-3 text-right">Outstanding</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {invoices.map((inv) => {
                  const methods = [
                    ...new Set((inv.payments || []).map((p) => p.payment_method)),
                  ].join(", ");
                  return (
                    <tr key={inv.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <span className="rounded bg-brand-50 px-2 py-0.5 font-bold text-brand-700">
                          Table {inv.table_number_snapshot}
                        </span>
                        <p className="mt-1 font-mono font-bold text-slate-900">
                          {inv.invoice_number}
                        </p>
                        {inv.elapsed_unpaid_minutes > 0 && (
                          <p className="mt-0.5 text-[11px] text-amber-700">
                            Unpaid {inv.elapsed_unpaid_minutes}m
                          </p>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-semibold text-slate-900">
                          {inv.customer_name_snapshot || "Guest"}
                        </p>
                        <p className="text-slate-500">
                          {inv.customer_mobile_snapshot || "Unverified"}
                        </p>
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-mono text-slate-700">
                          {(inv.order_numbers_snapshot || []).join(", ")}
                        </p>
                        <p className="text-[11px] text-slate-400">
                          Kitchen: {(inv.kitchen_statuses || []).join(", ") || "N/A"}
                        </p>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1">
                          <StatusBadge value={inv.payment_status} />
                          <StatusBadge value={inv.bill_status} />
                        </div>
                        {methods && (
                          <p className="mt-1 text-[11px] text-slate-500">Via: {methods}</p>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right font-semibold text-slate-900">
                        {formatCurrency(inv.grand_total)}
                      </td>
                      <td className="px-4 py-3 text-right font-semibold text-emerald-700">
                        {formatCurrency(inv.paid_amount)}
                      </td>
                      <td className="px-4 py-3 text-right font-bold text-rose-700">
                        {formatCurrency(inv.outstanding_amount)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex flex-wrap justify-end gap-1.5">
                          {Number(inv.outstanding_amount) > 0 && (
                            <button
                              type="button"
                              onClick={() => openPayModal(inv)}
                              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 font-semibold text-white hover:bg-emerald-700"
                            >
                              <Banknote className="h-3.5 w-3.5" />
                              Record Payment
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => setViewInvoice(inv)}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            <FileText className="h-3.5 w-3.5" />
                            View / PDF
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </main>

      {/* Record Cash / Counter Payment Modal */}
      {payInvoice && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between border-b border-slate-100 pb-3">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  Record Payment • {payInvoice.invoice_number}
                </h3>
                <p className="text-xs text-slate-500">
                  Table {payInvoice.table_number_snapshot} • Due:{" "}
                  <strong className="text-rose-700">
                    {formatCurrency(payInvoice.outstanding_amount)}
                  </strong>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setPayInvoice(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleRecordPayment} className="mt-4 space-y-3">
              {error && (
                <div className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">
                  {error}
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Amount (₹) *
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max={payInvoice.outstanding_amount}
                  required
                  value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Payment Method *
                </label>
                <select
                  value={payMethod}
                  onChange={(e) => setPayMethod(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="CASH">CASH</option>
                  <option value="UPI">UPI (Counter Verified)</option>
                  <option value="CARD">CARD (POS Verified)</option>
                </select>
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Reference / Receipt #
                </label>
                <input
                  type="text"
                  value={payRef}
                  onChange={(e) => setPayRef(e.target.value)}
                  placeholder="Optional UPI/POS reference"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Remarks / Notes
                </label>
                <input
                  type="text"
                  value={payRemarks}
                  onChange={(e) => setPayRemarks(e.target.value)}
                  placeholder="e.g., Partial cash received"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div className="flex gap-2 pt-2">
                <button
                  type="button"
                  disabled={recording}
                  onClick={() => setPayInvoice(null)}
                  className="w-1/3 rounded-xl border border-slate-300 py-2.5 text-xs font-bold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={recording}
                  className="w-2/3 rounded-xl bg-emerald-600 py-2.5 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-60"
                >
                  {recording ? "Recording..." : "Confirm Payment"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* View / Print / PDF Modal */}
      {viewInvoice && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
            <div className="no-print flex items-start justify-between border-b border-slate-200 pb-3">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  {viewInvoice.invoice_number} • Table {viewInvoice.table_number_snapshot}
                </h3>
                <p className="text-xs text-slate-500">
                  Status: {viewInvoice.payment_status} ({viewInvoice.bill_status})
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => openAuthenticatedInvoicePdf(viewInvoice.id, "a4")}
                  className="rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700"
                >
                  A4 PDF
                </button>
                <button
                  type="button"
                  onClick={() => openAuthenticatedInvoicePdf(viewInvoice.id, "thermal")}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  80mm Thermal PDF
                </button>
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700"
                >
                  <Printer className="h-3.5 w-3.5" />
                  Print
                </button>
                <button
                  type="button"
                  onClick={() => setViewInvoice(null)}
                  className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
            </div>

            <div className="mt-4 space-y-4 text-xs">
              <div className="rounded-xl bg-slate-50 p-4">
                <p className="text-sm font-bold text-slate-900">
                  {viewInvoice.restaurant_name_snapshot}
                </p>
                <p className="text-slate-600">{viewInvoice.restaurant_address_snapshot}</p>
                {viewInvoice.restaurant_gstin_snapshot && (
                  <p className="font-mono text-slate-700">
                    GSTIN: {viewInvoice.restaurant_gstin_snapshot}
                  </p>
                )}
                <div className="mt-2 flex flex-wrap justify-between gap-2 border-t border-slate-200 pt-2 text-slate-600">
                  <span>
                    Customer: <strong>{viewInvoice.customer_name_snapshot || "Guest"}</strong>{" "}
                    {viewInvoice.customer_mobile_snapshot}
                  </span>
                  <span>Orders: {(viewInvoice.order_numbers_snapshot || []).join(", ")}</span>
                </div>
              </div>

              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-1.5">Item</th>
                    <th className="py-1.5 text-right">Qty</th>
                    <th className="py-1.5 text-right">Taxable</th>
                    <th className="py-1.5 text-right">GST</th>
                    <th className="py-1.5 text-right">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(viewInvoice.items_snapshot || []).map((item, idx) => {
                    const gst = Number(item.cgst_amount || 0) + Number(item.sgst_amount || 0);
                    return (
                      <tr key={idx}>
                        <td className="py-1.5 font-medium text-slate-800">{item.name}</td>
                        <td className="py-1.5 text-right">{item.quantity}</td>
                        <td className="py-1.5 text-right">
                          {formatCurrency(item.taxable_amount)}
                        </td>
                        <td className="py-1.5 text-right">{item.gst_rate}%</td>
                        <td className="py-1.5 text-right font-semibold">
                          {formatCurrency(Number(item.taxable_amount || 0) + gst)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>

              <div className="space-y-1 rounded-xl border border-slate-200 p-4">
                <div className="flex justify-between">
                  <span>Subtotal</span>
                  <span>{formatCurrency(viewInvoice.subtotal)}</span>
                </div>
                <div className="flex justify-between text-emerald-700">
                  <span>Discount</span>
                  <span>-{formatCurrency(viewInvoice.discount_amount)}</span>
                </div>
                {Number(viewInvoice.points_discount_amount) > 0 && (
                  <div className="flex justify-between text-amber-700">
                    <span>Reward Points ({viewInvoice.points_redeemed} pts)</span>
                    <span>-{formatCurrency(viewInvoice.points_discount_amount)}</span>
                  </div>
                )}
                <div className="flex justify-between">
                  <span>Taxable Amount</span>
                  <span>{formatCurrency(viewInvoice.taxable_amount)}</span>
                </div>
                <div className="flex justify-between">
                  <span>CGST ({viewInvoice.cgst_rate}%)</span>
                  <span>{formatCurrency(viewInvoice.cgst_amount)}</span>
                </div>
                <div className="flex justify-between">
                  <span>SGST ({viewInvoice.sgst_rate}%)</span>
                  <span>{formatCurrency(viewInvoice.sgst_amount)}</span>
                </div>
                <div className="flex justify-between border-t border-slate-200 pt-2 text-sm font-bold text-slate-900">
                  <span>Grand Total</span>
                  <span>{formatCurrency(viewInvoice.grand_total)}</span>
                </div>
                <div className="flex justify-between text-emerald-700">
                  <span>Verified Paid</span>
                  <span>{formatCurrency(viewInvoice.paid_amount)}</span>
                </div>
                <div className="flex justify-between font-bold text-rose-700">
                  <span>Outstanding Balance</span>
                  <span>{formatCurrency(viewInvoice.outstanding_amount)}</span>
                </div>
              </div>

              {viewInvoice.audit_logs?.length > 0 && (
                <div className="no-print space-y-1.5">
                  <h4 className="font-bold text-slate-700">Audit Trail</h4>
                  {viewInvoice.audit_logs.map((log) => (
                    <div key={log.id} className="rounded-lg bg-slate-50 px-3 py-1.5 text-[11px]">
                      <strong>{log.action}</strong> ({log.actor_name}): {log.notes} •{" "}
                      {new Date(log.created_at).toLocaleString()}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* GST Settings Modal */}
      {showSettings && gstSettings && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-slate-900">GST &amp; Restaurant Settings</h3>
              <button
                type="button"
                onClick={() => setShowSettings(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSaveSettings} className="mt-4 space-y-3">
              <input
                type="text"
                required
                value={gstSettings.restaurant_name}
                onChange={(e) =>
                  setGstSettings({ ...gstSettings, restaurant_name: e.target.value })
                }
                placeholder="Restaurant Name"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <input
                type="text"
                value={gstSettings.gstin}
                onChange={(e) => setGstSettings({ ...gstSettings, gstin: e.target.value })}
                placeholder="GSTIN"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase"
              />
              <textarea
                rows={2}
                value={gstSettings.address}
                onChange={(e) => setGstSettings({ ...gstSettings, address: e.target.value })}
                placeholder="Address"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Default CGST (%)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={gstSettings.default_cgst_rate}
                    onChange={(e) =>
                      setGstSettings({ ...gstSettings, default_cgst_rate: e.target.value })
                    }
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Default SGST (%)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={gstSettings.default_sgst_rate}
                    onChange={(e) =>
                      setGstSettings({ ...gstSettings, default_sgst_rate: e.target.value })
                    }
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>
              <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700">
                <input
                  type="checkbox"
                  checked={Boolean(gstSettings.gst_enabled)}
                  onChange={(e) =>
                    setGstSettings({ ...gstSettings, gst_enabled: e.target.checked })
                  }
                />
                Enable GST Billing
              </label>

              <div className="flex gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowSettings(false)}
                  className="w-1/3 rounded-xl border border-slate-300 py-2 text-xs font-bold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingSettings}
                  className="w-2/3 rounded-xl bg-brand-600 py-2 text-xs font-bold text-white hover:bg-brand-700"
                >
                  {savingSettings ? "Saving..." : "Save Settings"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
