import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, RefreshCw, ShieldAlert, Sparkles, UserCheck, Wifi, WifiOff } from "lucide-react";
import { Link } from "react-router-dom";
import Navbar from "../../components/common/Navbar";
import StatusBadge from "../../components/common/StatusBadge";
import { fetchStaffList } from "../../api/authApi";
import { updateTable } from "../../api/tableApi";
import {
  acknowledgePaymentInquiry,
  fetchAdminServiceOverview,
  updateAdminComplaint,
} from "../../api/waiterApi";
import { useSmartDineSocket } from "../../hooks/useSmartDineSocket";

export default function AdminServicePage() {
  const [data, setData] = useState(null);
  const [waiters, setWaiters] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [activeTab, setActiveTab] = useState("COMPLAINTS");
  const [selectedComplaint, setSelectedComplaint] = useState(null);
  const [cmpForm, setCmpForm] = useState({
    priority: "HIGH",
    status: "IN_PROGRESS",
    resolution_action: "NONE",
    admin_instructions: "",
  });

  const loadOverview = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const [res, staff] = await Promise.all([
        fetchAdminServiceOverview(),
        fetchStaffList().catch(() => []),
      ]);
      setData(res);
      setWaiters(
        Array.isArray(staff)
          ? staff.filter((u) => u.role === "WAITER" && u.is_active)
          : []
      );
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load Admin service overview.");
    } finally {
      setLoading(false);
    }
  }, []);

  const handleAssignWaiter = async (tableId, waiterId) => {
    setError("");
    setFeedback("");
    try {
      await updateTable(tableId, { assigned_waiter: waiterId ? Number(waiterId) : null });
      setFeedback("Waiter assignment updated.");
      await loadOverview(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not assign waiter.");
    }
  };

  useEffect(() => {
    loadOverview();
    const timer = setInterval(() => loadOverview(true), 15000);
    return () => clearInterval(timer);
  }, [loadOverview]);

  const { connected: wsConnected } = useSmartDineSocket({
    mode: "staff",
    onEvent: () => loadOverview(true),
  });

  const openComplaintModal = (cmp) => {
    setSelectedComplaint(cmp);
    setCmpForm({
      priority: cmp.priority || "MEDIUM",
      status: cmp.status || "IN_PROGRESS",
      resolution_action: cmp.resolution_action || "NONE",
      admin_instructions: cmp.admin_instructions || "",
    });
  };

  const handleSaveComplaint = async (e) => {
    e.preventDefault();
    if (!selectedComplaint) return;
    try {
      await updateAdminComplaint(selectedComplaint.id, cmpForm);
      setFeedback(`Complaint ${selectedComplaint.complaint_number} updated.`);
      setSelectedComplaint(null);
      await loadOverview(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not update complaint.");
    }
  };

  const handleAcknowledgeInquiry = async (id) => {
    try {
      await acknowledgePaymentInquiry(id);
      setFeedback("Payment inquiry marked reviewed.");
      await loadOverview(true);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to acknowledge inquiry.");
    }
  };

  const summary = data?.summary || {};
  const tables = data?.tables || [];
  const complaints = data?.complaints || [];
  const inquiries = data?.payment_inquiries || [];
  const servedOrders = data?.served_orders || [];
  const cleaningLogs = data?.cleaning_logs || [];
  const auditLogs = data?.audit_logs || [];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <Navbar title="Admin Waiter & Service Operations" />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Waiter Service, Escalations & Cleaning Monitor</h1>
            <p className="text-sm text-slate-500">
              Track table waiter assignments, order serving audits, payment inquiries, escalated complaints & cleaning history.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                wsConnected
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : "border-amber-200 bg-amber-50 text-amber-800"
              }`}
            >
              {wsConnected ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
              {wsConnected ? "Live WS Active" : "Auto-Sync Polling"}
            </span>
            <button
              type="button"
              onClick={() => loadOverview()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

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
        {tables.some((t) => !t.assigned_waiter) && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
            <span>
              <strong>Waiter Assignment Required:</strong>{" "}
              {tables.filter((t) => !t.assigned_waiter).length} table(s) currently have no Waiter
              assigned. Waiters can only view &amp; serve orders for tables assigned to them.
            </span>
            <button
              type="button"
              onClick={() => setActiveTab("TABLES")}
              className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-amber-700"
            >
              Assign Waiters Now
            </button>
          </div>
        )}

        {/* Summary Cards */}
        <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase text-slate-500">Active Tables</p>
            <p className="mt-1 text-2xl font-bold">{summary.total_tables ?? 0}</p>
          </div>
          <div className="rounded-xl border border-rose-300 bg-rose-50 p-3.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase text-rose-700">Escalated Complaints</p>
            <p className="mt-1 text-2xl font-bold text-rose-900">{summary.escalated_complaints ?? 0}</p>
          </div>
          <div className="rounded-xl border border-orange-200 bg-orange-50 p-3.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase text-orange-700">Open Complaints</p>
            <p className="mt-1 text-2xl font-bold text-orange-900">{summary.open_complaints ?? 0}</p>
          </div>
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase text-amber-800">Payment Inquiries</p>
            <p className="mt-1 text-2xl font-bold text-amber-900">{summary.pending_payment_inquiries ?? 0}</p>
          </div>
          <div className="rounded-xl border border-yellow-200 bg-yellow-50 p-3.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase text-yellow-800">Waiting Cleaning</p>
            <p className="mt-1 text-2xl font-bold text-yellow-900">{summary.waiting_cleaning ?? 0}</p>
          </div>
          <div className="rounded-xl border border-cyan-200 bg-cyan-50 p-3.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase text-cyan-800">Cleaning In Progress</p>
            <p className="mt-1 text-2xl font-bold text-cyan-900">{summary.cleaning_in_progress ?? 0}</p>
          </div>
        </section>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
          {[
            { id: "COMPLAINTS", label: `Complaints & Escalations (${complaints.length})` },
            { id: "INQUIRIES", label: `Payment Inquiries (${inquiries.length})` },
            { id: "TABLES", label: `Tables & Waiters (${tables.length})` },
            { id: "SERVED", label: `Served Orders (${servedOrders.length})` },
            { id: "CLEANING", label: `Cleaning & Audit Logs (${cleaningLogs.length + auditLogs.length})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`rounded-lg px-3.5 py-2 text-xs font-semibold ${
                activeTab === tab.id
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {loading && !data ? (
          <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading service operations...
          </div>
        ) : (
          <>
            {activeTab === "COMPLAINTS" && (
              <section className="space-y-3">
                {complaints.length === 0 ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                    No complaints recorded.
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
                          {cmp.order_number && (
                            <span className="text-xs text-slate-500">• {cmp.order_number}</span>
                          )}
                          <StatusBadge value={cmp.priority} />
                          <StatusBadge value={cmp.status} />
                          {cmp.resolution_action && cmp.resolution_action !== "NONE" && (
                            <StatusBadge value={cmp.resolution_action} />
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => openComplaintModal(cmp)}
                          className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                        >
                          <ShieldAlert className="h-3.5 w-3.5" />
                          Review / Instruct
                        </button>
                      </div>
                      <p className="font-semibold text-slate-900">{cmp.title}</p>
                      <p className="text-sm text-slate-600">{cmp.description}</p>
                      <div className="flex flex-wrap gap-4 text-xs text-slate-500">
                        <span>Raised by: {cmp.raised_by_name}</span>
                        {cmp.waiter_notes && <span>Waiter notes: {cmp.waiter_notes}</span>}
                        {cmp.admin_instructions && (
                          <span className="text-indigo-700 font-medium">
                            Instructions: {cmp.admin_instructions}
                          </span>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </section>
            )}

            {activeTab === "INQUIRIES" && (
              <section className="space-y-3">
                <div className="flex justify-end">
                  <Link
                    to="/admin/billing"
                    className="rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    Open Billing & Payment Verification
                  </Link>
                </div>
                {inquiries.length === 0 ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                    No Waiter payment inquiries recorded yet.
                  </div>
                ) : (
                  inquiries.map((inq) => (
                    <div
                      key={inq.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-slate-900">Table {inq.table_number}</span>
                          {inq.invoice_number && (
                            <span className="font-mono text-xs text-slate-600">{inq.invoice_number}</span>
                          )}
                          <StatusBadge value={inq.customer_response} />
                        </div>
                        <p className="text-xs text-slate-600">
                          Waiter: <strong>{inq.waiter_name}</strong> • Gateway:{" "}
                          <span className="font-mono">{inq.gateway_status_snapshot}</span>
                        </p>
                        {inq.notes && <p className="text-sm text-slate-700">{inq.notes}</p>}
                      </div>
                      {inq.admin_reviewed_at ? (
                        <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700">
                          <CheckCircle2 className="h-4 w-4" />
                          Reviewed by {inq.admin_reviewed_by_name}
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleAcknowledgeInquiry(inq.id)}
                          className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                        >
                          Acknowledge Inquiry
                        </button>
                      )}
                    </div>
                  ))
                )}
              </section>
            )}

            {activeTab === "TABLES" && (
              <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
                <table className="min-w-full divide-y divide-slate-200 text-sm">
                  <thead className="bg-slate-50 text-left text-xs font-semibold uppercase text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Table</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Cleaning State</th>
                      <th className="px-4 py-3">Assigned Waiter</th>
                      <th className="px-4 py-3">Last Cleaned</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {tables.map((t) => (
                      <tr key={t.id}>
                        <td className="px-4 py-3 font-bold text-slate-900">{t.table_number}</td>
                        <td className="px-4 py-3"><StatusBadge value={t.status} /></td>
                        <td className="px-4 py-3 text-xs font-semibold text-slate-600">{t.cleaning_status}</td>
                        <td className="px-4 py-3">
                          <select
                            value={t.assigned_waiter || ""}
                            onChange={(e) => handleAssignWaiter(t.id, e.target.value)}
                            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-800"
                          >
                            <option value="">Unassigned</option>
                            {waiters.map((w) => (
                              <option key={w.id} value={w.id}>
                                {w.full_name} (@{w.username})
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-4 py-3 text-xs text-slate-500">
                          {t.last_cleaned_at
                            ? `${t.last_cleaned_by_name || "Waiter"} • ${new Date(t.last_cleaned_at).toLocaleString()}`
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}

            {activeTab === "SERVED" && (
              <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
                <table className="min-w-full divide-y divide-slate-200 text-sm">
                  <thead className="bg-slate-50 text-left text-xs font-semibold uppercase text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Order</th>
                      <th className="px-4 py-3">Table</th>
                      <th className="px-4 py-3">Customer</th>
                      <th className="px-4 py-3">Served By</th>
                      <th className="px-4 py-3">Served At</th>
                      <th className="px-4 py-3">Net Amount</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {servedOrders.map((ord) => (
                      <tr key={ord.id}>
                        <td className="px-4 py-3 font-mono text-xs font-bold">{ord.order_number}</td>
                        <td className="px-4 py-3 font-semibold">{ord.table_number}</td>
                        <td className="px-4 py-3">{ord.customer_name || "Guest"}</td>
                        <td className="px-4 py-3 text-xs font-semibold text-teal-700">
                          {ord.served_by_name || "—"}
                        </td>
                        <td className="px-4 py-3 text-xs text-slate-500">
                          {ord.served_at ? new Date(ord.served_at).toLocaleString() : "—"}
                        </td>
                        <td className="px-4 py-3 font-semibold">₹{ord.net_amount}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}

            {activeTab === "CLEANING" && (
              <section className="grid gap-6 lg:grid-cols-2">
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
                  <h3 className="flex items-center gap-2 font-bold text-slate-900">
                    <Sparkles className="h-4 w-4 text-cyan-600" />
                    Cleaning Completion History
                  </h3>
                  {cleaningLogs.map((cl) => (
                    <div key={cl.id} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-slate-900">
                          Table {cl.table_number} • {cl.waiter_name}
                        </span>
                        <StatusBadge value={cl.status} />
                      </div>
                      <p className="mt-1 text-slate-500">
                        Started: {new Date(cl.started_at).toLocaleString()}
                        {cl.completed_at ? ` | Completed: ${new Date(cl.completed_at).toLocaleString()}` : ""}
                      </p>
                      {cl.notes && <p className="mt-1 text-slate-700">{cl.notes}</p>}
                    </div>
                  ))}
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
                  <h3 className="font-bold text-slate-900">Staff Operational Audit Log</h3>
                  <div className="max-h-96 space-y-2 overflow-y-auto pr-1">
                    {auditLogs.map((log) => (
                      <div key={log.id} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-slate-800">{log.action}</span>
                          <span className="text-[11px] text-slate-400">
                            {new Date(log.created_at).toLocaleString()}
                          </span>
                        </div>
                        <p className="text-slate-600">
                          {log.actor_name || "System"} ({log.actor_role || "SYSTEM"}) • {log.details}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              </section>
            )}
          </>
        )}
      </main>

      {/* MODAL: ADMIN COMPLAINT REVIEW */}
      {selectedComplaint && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <form
            onSubmit={handleSaveComplaint}
            className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl space-y-4"
          >
            <h2 className="text-lg font-bold text-slate-900">
              Review {selectedComplaint.complaint_number} • Table {selectedComplaint.table_number}
            </h2>
            <p className="text-sm text-slate-600">{selectedComplaint.description}</p>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Priority</label>
                <select
                  value={cmpForm.priority}
                  onChange={(e) => setCmpForm((f) => ({ ...f, priority: e.target.value }))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="LOW">Low</option>
                  <option value="MEDIUM">Medium</option>
                  <option value="HIGH">High</option>
                  <option value="CRITICAL">Critical</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Status</label>
                <select
                  value={cmpForm.status}
                  onChange={(e) => setCmpForm((f) => ({ ...f, status: e.target.value }))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="IN_PROGRESS">In Progress</option>
                  <option value="ESCALATED">Escalated</option>
                  <option value="RESOLVED">Resolved</option>
                </select>
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Admin Approval / Action</label>
              <select
                value={cmpForm.resolution_action}
                onChange={(e) => setCmpForm((f) => ({ ...f, resolution_action: e.target.value }))}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="NONE">None</option>
                <option value="RESOLVED_MINOR">Resolved by Waiter</option>
                <option value="REPLACEMENT_APPROVED">Replacement Approved</option>
                <option value="REFUND_APPROVED">Refund Approved</option>
                <option value="OTHER">Other Admin Action</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Instructions for Waiter
              </label>
              <textarea
                rows={3}
                value={cmpForm.admin_instructions}
                onChange={(e) => setCmpForm((f) => ({ ...f, admin_instructions: e.target.value }))}
                placeholder="Instructions or approval notes sent back to the Waiter..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setSelectedComplaint(null)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Save Admin Response
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
