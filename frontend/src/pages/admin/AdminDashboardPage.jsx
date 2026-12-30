import { useEffect, useState } from "react";
import {
  AlertTriangle,
  BadgePercent,
  ClipboardList,
  KeyRound,
  QrCode,
  Receipt,
  UserPlus,
  Users,
  Utensils,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";
import { createStaffMember, fetchStaffList, updateStaffMember } from "../../api/authApi";
import { fetchPaymentAlerts } from "../../api/billingApi";
import CouponAnalyticsPanel from "../../components/admin/CouponAnalyticsPanel";
import Loader from "../../components/common/Loader";
import Navbar from "../../components/common/Navbar";
import StatusBadge from "../../components/common/StatusBadge";
import { formatCurrency } from "../../utils/formatCurrency";

function extractError(err) {
  const data = err?.response?.data;
  if (!data) return "Request failed. Please try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  if (data.password) return [].concat(data.password)[0];
  return JSON.stringify(data);
}

export default function AdminDashboardPage() {
  const [staff, setStaff] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [form, setForm] = useState({
    username: "",
    email: "",
    full_name: "",
    role: "KITCHEN",
    phone: "",
    password: "",
  });
  const [saving, setSaving] = useState(false);

  const [resetTarget, setResetTarget] = useState(null);
  const [newPassword, setNewPassword] = useState("");
  const [resetError, setResetError] = useState("");
  const [resetting, setResetting] = useState(false);
  const [paymentAlerts, setPaymentAlerts] = useState([]);

  const loadStaff = async () => {
    try {
      const [staffData, alertData] = await Promise.all([
        fetchStaffList(),
        fetchPaymentAlerts().catch(() => ({ alerts: [] })),
      ]);
      setStaff(staffData.results || staffData);
      setPaymentAlerts(alertData?.alerts || []);
    } catch (_err) {
      setError("Unable to load staff list.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStaff();
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      const created = await createStaffMember({
        ...form,
        username: form.username.trim(),
        email: form.email.trim(),
        full_name: form.full_name.trim(),
      });
      setForm({ username: "", email: "", full_name: "", role: "KITCHEN", phone: "", password: "" });
      setSuccess(`Staff account @${created.username} (${created.role}) created successfully.`);
      await loadStaff();
    } catch (err) {
      setError(extractError(err));
    } finally {
      setSaving(false);
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    if (!resetTarget) return;
    setResetting(true);
    setResetError("");
    setSuccess("");
    try {
      await updateStaffMember(resetTarget.id, { password: newPassword });
      const uname = resetTarget.username;
      setResetTarget(null);
      setNewPassword("");
      setSuccess(`Password updated for @${uname}. You can now sign in with the new password.`);
    } catch (err) {
      setResetError(extractError(err));
    } finally {
      setResetting(false);
    }
  };

  const handleToggleActive = async (member) => {
    setError("");
    setSuccess("");
    try {
      await updateStaffMember(member.id, { is_active: !member.is_active });
      await loadStaff();
    } catch (err) {
      setError(extractError(err));
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar title="Admin Portal" />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {paymentAlerts.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900 shadow-sm">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
              <div>
                <p className="text-sm font-bold">
                  {paymentAlerts.length} Unpaid / Partially Paid Bill
                  {paymentAlerts.length === 1 ? "" : "s"} Pending
                </p>
                <p className="mt-0.5 text-amber-800">
                  Latest: Table {paymentAlerts[0].table_number} ({paymentAlerts[0].invoice_number}) •{" "}
                  Due {formatCurrency(paymentAlerts[0].outstanding_amount)} •{" "}
                  {paymentAlerts[0].elapsed_minutes}m elapsed
                </p>
              </div>
            </div>
            <Link
              to="/admin/billing"
              className="rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-amber-700"
            >
              Open Payment Monitor
            </Link>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <Link
            to="/admin/tables"
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-brand-400"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-brand-50 text-brand-600">
              <QrCode className="h-5 w-5" />
            </div>
            <div>
              <p className="font-semibold text-slate-900">Tables &amp; QR Codes</p>
              <p className="text-xs text-slate-500">Create tables, download &amp; rotate QR PNGs</p>
            </div>
          </Link>

          <Link
            to="/admin/menu"
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-brand-400"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
              <Utensils className="h-5 w-5" />
            </div>
            <div>
              <p className="font-semibold text-slate-900">Menu &amp; Categories</p>
              <p className="text-xs text-slate-500">Manage dishes, prices, photos &amp; availability</p>
            </div>
          </Link>

          <Link
            to="/admin/orders"
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-brand-400"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <ClipboardList className="h-5 w-5" />
            </div>
            <div>
              <p className="font-semibold text-slate-900">Orders Monitor</p>
              <p className="text-xs text-slate-500">View &amp; track all table orders live</p>
            </div>
          </Link>

          <Link
            to="/admin/discounts"
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-brand-400"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
              <BadgePercent className="h-5 w-5" />
            </div>
            <div>
              <p className="font-semibold text-slate-900">Loyalty, Rewards &amp; Discounts</p>
              <p className="text-xs text-slate-500">Offers, reward points &amp; analytics</p>
            </div>
          </Link>

          <Link
            to="/admin/billing"
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-brand-400"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-rose-50 text-rose-600">
              <Receipt className="h-5 w-5" />
            </div>
            <div>
              <p className="font-semibold text-slate-900">Billing &amp; GST</p>
              <p className="text-xs text-slate-500">Invoices, PDF &amp; unpaid alerts</p>
            </div>
          </Link>
        </div>

        <CouponAnalyticsPanel compact showManageLink />

        <div className="grid gap-6 lg:grid-cols-3">
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <UserPlus className="h-5 w-5 text-brand-600" />
              <h2 className="text-base font-semibold text-slate-900">Add Staff Account</h2>
            </div>

            {success && (
              <div className="mb-3 rounded-lg border border-emerald-200 bg-emerald-50 p-2.5 text-xs font-medium text-emerald-800">
                {success}
              </div>
            )}

            {error && (
              <div className="mb-3 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">
                {error}
              </div>
            )}

            <form onSubmit={handleCreate} className="space-y-3">
              <input
                type="text"
                required
                placeholder="Full Name"
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <input
                type="text"
                required
                placeholder="Username"
                value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <input
                type="email"
                required
                placeholder="Email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <input
                type="text"
                placeholder="Phone (optional)"
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <select
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="WAITER">Waiter / Service Staff</option>
                <option value="KITCHEN">Kitchen Staff</option>
                <option value="ADMIN">Admin</option>
              </select>
              <input
                type="password"
                required
                placeholder="Password (min 8 chars)"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <button
                type="submit"
                disabled={saving}
                className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
              >
                {saving ? "Creating..." : "Create Staff User"}
              </button>
            </form>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
            <div className="mb-4 flex items-center gap-2">
              <Users className="h-5 w-5 text-brand-600" />
              <h2 className="text-base font-semibold text-slate-900">Staff Directory</h2>
            </div>

            {loading ? (
              <Loader label="Loading staff..." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                      <th className="py-2 pr-3">Name</th>
                      <th className="py-2 pr-3">Username</th>
                      <th className="py-2 pr-3">Role</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {staff.map((member) => (
                      <tr key={member.id}>
                        <td className="py-2.5 pr-3 font-medium text-slate-900">{member.full_name}</td>
                        <td className="py-2.5 pr-3 text-slate-600">@{member.username}</td>
                        <td className="py-2.5 pr-3">
                          <StatusBadge value={member.role} />
                        </td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={`text-xs font-semibold ${
                              member.is_active ? "text-emerald-600" : "text-slate-400"
                            }`}
                          >
                            {member.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td className="py-2.5 text-right">
                          <div className="inline-flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => {
                                setResetTarget(member);
                                setNewPassword("");
                                setResetError("");
                              }}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                            >
                              <KeyRound className="h-3 w-3" />
                              Reset Password
                            </button>
                            <button
                              type="button"
                              onClick={() => handleToggleActive(member)}
                              className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                            >
                              {member.is_active ? "Deactivate" : "Activate"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </main>

      {resetTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-xl">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  Reset Password for @{resetTarget.username}
                </h3>
                <p className="text-xs text-slate-500">
                  {resetTarget.full_name} ({resetTarget.role})
                </p>
              </div>
              <button
                type="button"
                onClick={() => setResetTarget(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleResetPassword} className="mt-4 space-y-3">
              {resetError && (
                <div className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">
                  {resetError}
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  New Password (min 8 characters, not all numeric) *
                </label>
                <input
                  type="password"
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Enter new password"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div className="flex gap-2 pt-1">
                <button
                  type="button"
                  disabled={resetting}
                  onClick={() => setResetTarget(null)}
                  className="w-1/2 rounded-lg border border-slate-300 py-2 text-xs font-semibold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={resetting}
                  className="w-1/2 rounded-lg bg-brand-600 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
                >
                  {resetting ? "Saving..." : "Save Password"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
