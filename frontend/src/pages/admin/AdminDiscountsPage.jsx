import {
  Award,
  BadgePercent,
  BarChart3,
  CheckCircle2,
  History,
  Pencil,
  Plus,
  Power,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  createAdminDiscount,
  deleteAdminDiscount,
  fetchAdminDiscounts,
  fetchDiscountUsages,
  toggleAdminDiscount,
  updateAdminDiscount,
} from "../../api/discountsApi";
import CouponAnalyticsPanel from "../../components/admin/CouponAnalyticsPanel";
import RewardProgramPanel from "../../components/admin/RewardProgramPanel";
import Loader from "../../components/common/Loader";
import Navbar from "../../components/common/Navbar";
import StatusBadge from "../../components/common/StatusBadge";
import { formatCurrency } from "../../utils/formatCurrency";

const RULE_LABELS = {
  FIRST_ORDER: "New Customer (1st Order)",
  SECOND_ORDER: "Returning (2nd Order)",
  REPEAT_ORDER: "Repeat Customer",
  PROMOTIONAL: "Promotional Segment",
};

function formatSegmentLabel(disc) {
  if (disc.rule_type === "FIRST_ORDER") return "New customers (0 completed)";
  if (disc.rule_type === "SECOND_ORDER") return "2nd visit (1 completed)";
  const min = disc.min_completed_orders ?? 0;
  const max = disc.max_completed_orders;
  if (max !== null && max !== undefined) return `${min}–${max} completed orders`;
  return `${min}+ completed orders`;
}

function toLocalInputValue(isoString) {
  if (!isoString) return "";
  const d = new Date(isoString);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

function defaultFormState() {
  const now = new Date();
  const nextWeek = new Date(now.getTime() + 7 * 24 * 60 * 60 * 1000);
  return {
    name: "",
    promo_code: "",
    description: "",
    rule_type: "FIRST_ORDER",
    discount_type: "PERCENTAGE",
    discount_value: "",
    min_order_amount: "0",
    max_discount_amount: "",
    min_completed_orders: "0",
    max_completed_orders: "",
    total_usage_limit: "",
    per_customer_limit: "1",
    valid_from: toLocalInputValue(now.toISOString()),
    valid_until: toLocalInputValue(nextWeek.toISOString()),
    is_active: true,
  };
}

function extractError(err) {
  const data = err?.response?.data;
  if (!data) return "Request failed. Please verify the fields and try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  const firstKey = Object.keys(data)[0];
  if (firstKey) return `${firstKey}: ${[].concat(data[firstKey])[0]}`;
  return JSON.stringify(data);
}

export default function AdminDiscountsPage() {
  const [searchParams] = useSearchParams();
  const initialTab =
    searchParams.get("tab") === "analytics"
      ? "ANALYTICS"
      : searchParams.get("tab") === "rewards"
      ? "REWARDS"
      : searchParams.get("tab") === "usages"
      ? "USAGES"
      : "DISCOUNTS";
  const [activeTab, setActiveTab] = useState(initialTab); // DISCOUNTS | REWARDS | ANALYTICS | USAGES
  const [discounts, setDiscounts] = useState([]);
  const [usages, setUsages] = useState([]);
  const [usageFilterDiscount, setUsageFilterDiscount] = useState(null);
  const [usageStatusFilter, setUsageStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [editingDiscount, setEditingDiscount] = useState(null);
  const [form, setForm] = useState(defaultFormState);
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState("");
  const [error, setError] = useState("");

  const loadDiscounts = async () => {
    setLoading(true);
    try {
      const data = await fetchAdminDiscounts();
      setDiscounts(Array.isArray(data) ? data : []);
      setError("");
    } catch (err) {
      setError(extractError(err));
    } finally {
      setLoading(false);
    }
  };

  const loadUsages = async (discountId = usageFilterDiscount, statusVal = usageStatusFilter) => {
    setLoading(true);
    try {
      const data = await fetchDiscountUsages({
        discountId,
        status: statusVal,
      });
      setUsages(Array.isArray(data) ? data : []);
      setError("");
    } catch (err) {
      setError(extractError(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDiscounts();
  }, []);

  useEffect(() => {
    if (activeTab === "USAGES") {
      loadUsages(usageFilterDiscount, usageStatusFilter);
    }
  }, [activeTab, usageFilterDiscount, usageStatusFilter]);

  const openCreateForm = () => {
    setEditingDiscount(null);
    setForm(defaultFormState());
    setError("");
    setShowForm(true);
  };

  const openEditForm = (disc) => {
    setEditingDiscount(disc);
    setForm({
      name: disc.name || "",
      promo_code: disc.promo_code || "",
      description: disc.description || "",
      rule_type: disc.rule_type,
      discount_type: disc.discount_type,
      discount_value: String(disc.discount_value),
      min_order_amount: String(disc.min_order_amount ?? "0"),
      max_discount_amount: disc.max_discount_amount ? String(disc.max_discount_amount) : "",
      min_completed_orders: String(disc.min_completed_orders ?? "0"),
      max_completed_orders:
        disc.max_completed_orders !== null && disc.max_completed_orders !== undefined
          ? String(disc.max_completed_orders)
          : "",
      total_usage_limit: disc.total_usage_limit ? String(disc.total_usage_limit) : "",
      per_customer_limit: String(disc.per_customer_limit ?? "1"),
      valid_from: toLocalInputValue(disc.valid_from),
      valid_until: toLocalInputValue(disc.valid_until),
      is_active: Boolean(disc.is_active),
    });
    setError("");
    setShowForm(true);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    setSuccess("");

    const payload = {
      name: form.name.trim(),
      promo_code: form.promo_code.trim() || null,
      description: form.description.trim(),
      rule_type: form.rule_type,
      discount_type: form.discount_type,
      discount_value: form.discount_value,
      min_order_amount: form.min_order_amount || "0.00",
      max_discount_amount: form.max_discount_amount ? form.max_discount_amount : null,
      min_completed_orders:
        form.rule_type === "FIRST_ORDER"
          ? 0
          : form.rule_type === "SECOND_ORDER"
          ? 1
          : Number(form.min_completed_orders || (form.rule_type === "REPEAT_ORDER" ? 1 : 0)),
      max_completed_orders:
        form.rule_type === "FIRST_ORDER"
          ? 0
          : form.rule_type === "SECOND_ORDER"
          ? 1
          : form.max_completed_orders !== ""
          ? Number(form.max_completed_orders)
          : null,
      total_usage_limit: form.total_usage_limit ? Number(form.total_usage_limit) : null,
      per_customer_limit: Number(form.per_customer_limit || 1),
      valid_from: new Date(form.valid_from).toISOString(),
      valid_until: new Date(form.valid_until).toISOString(),
      is_active: Boolean(form.is_active),
    };

    try {
      if (editingDiscount) {
        const updated = await updateAdminDiscount(editingDiscount.id, payload);
        setSuccess(`Discount "${updated.name}" updated successfully.`);
      } else {
        const created = await createAdminDiscount(payload);
        setSuccess(`Discount "${created.name}" created successfully.`);
      }
      setShowForm(false);
      await loadDiscounts();
    } catch (err) {
      setError(extractError(err));
    } finally {
      setSaving(false);
    }
  };

  const handleToggle = async (disc) => {
    setError("");
    setSuccess("");
    try {
      const updated = await toggleAdminDiscount(disc.id);
      setSuccess(
        `Discount "${updated.name}" is now ${updated.is_active ? "Active" : "Inactive"}.`
      );
      await loadDiscounts();
    } catch (err) {
      setError(extractError(err));
    }
  };

  const handleDelete = async (disc) => {
    if (!window.confirm(`Delete or deactivate "${disc.name}"?`)) return;
    setError("");
    setSuccess("");
    try {
      await deleteAdminDiscount(disc.id);
      setSuccess(`Discount "${disc.name}" updated/removed.`);
      await loadDiscounts();
    } catch (err) {
      setError(extractError(err));
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar title="Loyalty & Discounts" />
      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center gap-3">
            <BadgePercent className="h-6 w-6 text-brand-600" />
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Loyalty &amp; Discount Management
              </h2>
              <p className="text-xs text-slate-500">
                Configure single-best non-stackable offers for First Order, Second Order, Repeat, and Promotional tiers
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setActiveTab("DISCOUNTS");
                setUsageFilterDiscount(null);
              }}
              className={`rounded-lg px-3.5 py-2 text-xs font-semibold ${
                activeTab === "DISCOUNTS"
                  ? "bg-brand-600 text-white"
                  : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              Discounts ({discounts.length})
            </button>
            <button
              type="button"
              onClick={() => {
                setUsageFilterDiscount(null);
                setActiveTab("REWARDS");
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold ${
                activeTab === "REWARDS"
                  ? "bg-brand-600 text-white"
                  : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <Award className="h-3.5 w-3.5" />
              Rewards &amp; Points
            </button>
            <button
              type="button"
              onClick={() => {
                setUsageFilterDiscount(null);
                setActiveTab("ANALYTICS");
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold ${
                activeTab === "ANALYTICS"
                  ? "bg-brand-600 text-white"
                  : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" />
              Analytics &amp; Reports
            </button>
            <button
              type="button"
              onClick={() => {
                setUsageFilterDiscount(null);
                setActiveTab("USAGES");
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold ${
                activeTab === "USAGES"
                  ? "bg-brand-600 text-white"
                  : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <History className="h-3.5 w-3.5" />
              Usage History
            </button>
            <button
              type="button"
              onClick={openCreateForm}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-emerald-700"
            >
              <Plus className="h-4 w-4" />
              Add Discount
            </button>
          </div>
        </div>

        {success && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            <span>{success}</span>
          </div>
        )}

        {error && !showForm && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
            {error}
          </div>
        )}

        {activeTab === "DISCOUNTS" &&
          (loading ? (
            <Loader label="Loading discounts..." />
          ) : discounts.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
              <BadgePercent className="mx-auto mb-2 h-8 w-8 text-slate-300" />
              <p className="text-sm font-semibold text-slate-700">No discounts configured yet</p>
              <p className="mt-1 text-xs text-slate-500">
                Create a First Order, Second Order, Repeat Order, or Promotional discount to reward diners.
              </p>
            </div>
          ) : (
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {discounts.map((disc) => (
                <div
                  key={disc.id}
                  className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2 border-b border-slate-100 pb-3">
                      <div>
                        <span className="inline-block rounded bg-brand-50 px-2 py-0.5 text-[11px] font-bold text-brand-700">
                          {RULE_LABELS[disc.rule_type] || disc.rule_type}
                        </span>
                        <h3 className="mt-1 text-sm font-bold text-slate-900">{disc.name}</h3>
                        {disc.promo_code && (
                          <p className="mt-0.5 font-mono text-xs font-semibold text-indigo-700">
                            Code: {disc.promo_code}
                          </p>
                        )}
                      </div>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                          disc.is_active
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-slate-200 text-slate-600"
                        }`}
                      >
                        {disc.is_active ? "Active" : "Inactive"}
                      </span>
                    </div>

                    {disc.description && (
                      <p className="text-xs text-slate-600">{disc.description}</p>
                    )}

                    <div className="grid grid-cols-2 gap-2 rounded-lg bg-slate-50 p-3 text-xs">
                      <div>
                        <p className="text-slate-400">Discount</p>
                        <p className="font-bold text-slate-900">
                          {disc.discount_type === "PERCENTAGE"
                            ? `${disc.discount_value}%`
                            : formatCurrency(disc.discount_value)}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-400">Min Subtotal</p>
                        <p className="font-semibold text-slate-800">
                          {formatCurrency(disc.min_order_amount)}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-400">Max Cap</p>
                        <p className="font-semibold text-slate-800">
                          {disc.max_discount_amount
                            ? formatCurrency(disc.max_discount_amount)
                            : "No cap"}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-400">Redemptions</p>
                        <p className="font-semibold text-slate-800">
                          {disc.current_usage_count}
                          {disc.total_usage_limit ? ` / ${disc.total_usage_limit}` : ""} (Per cust:{" "}
                          {disc.per_customer_limit})
                        </p>
                      </div>
                    </div>

                    <p className="text-[11px] font-medium text-slate-500">
                      Eligibility: {formatSegmentLabel(disc)}
                    </p>
                    <p className="text-[11px] text-slate-400">
                      Valid: {new Date(disc.valid_from).toLocaleDateString()} –{" "}
                      {new Date(disc.valid_until).toLocaleDateString()}
                    </p>
                  </div>

                  <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
                    <button
                      type="button"
                      onClick={() => openEditForm(disc)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleToggle(disc)}
                      className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                    >
                      <Power className="h-3.5 w-3.5" />
                      {disc.is_active ? "Deactivate" : "Activate"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setUsageFilterDiscount(disc.id);
                        setActiveTab("USAGES");
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                    >
                      <History className="h-3.5 w-3.5" />
                      Usages
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(disc)}
                      className="ml-auto inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ))}

        {activeTab === "USAGES" && (
          <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-slate-900">
                Discount Usage Audit Ledger
                {usageFilterDiscount ? ` (Filter: Discount #${usageFilterDiscount})` : ""}
              </h3>

              <div className="flex flex-wrap items-center gap-2">
                {usageFilterDiscount && (
                  <button
                    type="button"
                    onClick={() => setUsageFilterDiscount(null)}
                    className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-semibold text-slate-600"
                  >
                    Show All Discounts
                  </button>
                )}
                <select
                  value={usageStatusFilter}
                  onChange={(e) => setUsageStatusFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700"
                >
                  <option value="">All Statuses</option>
                  <option value="APPLIED">APPLIED</option>
                  <option value="REDEEMED">REDEEMED</option>
                  <option value="RELEASED">RELEASED</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] text-slate-500">Active Offers</p>
                <p className="text-base font-bold text-slate-900">
                  {discounts.filter((d) => d.is_active).length} / {discounts.length}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] text-slate-500">Records Shown</p>
                <p className="text-base font-bold text-slate-900">{usages.length}</p>
              </div>
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
                <p className="text-[11px] text-emerald-700">Redeemed Count</p>
                <p className="text-base font-bold text-emerald-900">
                  {usages.filter((u) => u.status === "REDEEMED").length}
                </p>
              </div>
              <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3">
                <p className="text-[11px] text-indigo-700">Total Savings Granted</p>
                <p className="text-base font-bold text-indigo-900">
                  {formatCurrency(
                    usages
                      .filter((u) => u.status !== "RELEASED")
                      .reduce((acc, u) => acc + Number(u.discount_amount_applied || 0), 0)
                  )}
                </p>
              </div>
            </div>

            {loading ? (
              <Loader label="Loading usage records..." />
            ) : usages.length === 0 ? (
              <p className="py-8 text-center text-sm text-slate-400">
                No discount usage records found yet.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 uppercase text-slate-500">
                      <th className="py-2 pr-3">Customer</th>
                      <th className="py-2 pr-3">Order / Table</th>
                      <th className="py-2 pr-3">Discount Rule</th>
                      <th className="py-2 pr-3">Saved</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2">Updated</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {usages.map((u) => (
                      <tr key={u.id}>
                        <td className="py-2.5 pr-3">
                          <p className="font-semibold text-slate-900">{u.customer_name}</p>
                          <p className="text-slate-500">{u.customer_mobile}</p>
                        </td>
                        <td className="py-2.5 pr-3">
                          <p className="font-mono font-semibold text-slate-800">{u.order_number}</p>
                          <p className="text-slate-500">
                            Table {u.table_number} • {u.order_status}
                          </p>
                        </td>
                        <td className="py-2.5 pr-3">
                          <p className="font-semibold text-slate-800">{u.discount_name}</p>
                          <p className="text-slate-400">{u.discount_rule_type}</p>
                        </td>
                        <td className="py-2.5 pr-3 font-bold text-emerald-700">
                          -{formatCurrency(u.discount_amount_applied)}
                        </td>
                        <td className="py-2.5 pr-3">
                          <StatusBadge value={u.status} />
                        </td>
                        <td className="py-2.5 text-slate-500">
                          {new Date(u.updated_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {activeTab === "ANALYTICS" && <CouponAnalyticsPanel />}

        {activeTab === "REWARDS" && <RewardProgramPanel />}
      </main>

      {showForm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-slate-900">
                {editingDiscount ? `Edit Discount: ${editingDiscount.name}` : "Create Discount Rule"}
              </h3>
              <button
                type="button"
                onClick={() => setShowForm(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-4 space-y-4">
              {error && (
                <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                  {error}
                </div>
              )}

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Discount Name *
                  </label>
                  <input
                    type="text"
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="e.g., Welcome 15% Off"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Promo Code (Optional)
                  </label>
                  <input
                    type="text"
                    value={form.promo_code}
                    onChange={(e) => setForm({ ...form, promo_code: e.target.value.toUpperCase() })}
                    placeholder="e.g., WELCOME15"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm uppercase"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Description
                </label>
                <textarea
                  rows={2}
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  placeholder="Customer-facing offer details..."
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Applicable Type *
                  </label>
                  <select
                    value={form.rule_type}
                    onChange={(e) => setForm({ ...form, rule_type: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  >
                    <option value="FIRST_ORDER">FIRST_ORDER</option>
                    <option value="SECOND_ORDER">SECOND_ORDER</option>
                    <option value="REPEAT_ORDER">REPEAT_ORDER</option>
                    <option value="PROMOTIONAL">PROMOTIONAL</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Discount Mode *
                  </label>
                  <select
                    value={form.discount_type}
                    onChange={(e) => setForm({ ...form, discount_type: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  >
                    <option value="PERCENTAGE">PERCENTAGE (%)</option>
                    <option value="FIXED">FIXED (₹)</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Value *
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    required
                    value={form.discount_value}
                    onChange={(e) => setForm({ ...form, discount_value: e.target.value })}
                    placeholder={form.discount_type === "PERCENTAGE" ? "15" : "100"}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Min Subtotal (₹)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={form.min_order_amount}
                    onChange={(e) => setForm({ ...form, min_order_amount: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Max Cap (₹, optional)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={form.max_discount_amount}
                    onChange={(e) => setForm({ ...form, max_discount_amount: e.target.value })}
                    placeholder="No cap"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Per-Customer Limit *
                  </label>
                  <input
                    type="number"
                    min="1"
                    required
                    value={form.per_customer_limit}
                    onChange={(e) => setForm({ ...form, per_customer_limit: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Total Usage Limit (Optional)
                  </label>
                  <input
                    type="number"
                    min="1"
                    value={form.total_usage_limit}
                    onChange={(e) => setForm({ ...form, total_usage_limit: e.target.value })}
                    placeholder="Unlimited"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                {(form.rule_type === "REPEAT_ORDER" || form.rule_type === "PROMOTIONAL") && (
                  <>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        Min Completed Orders
                      </label>
                      <input
                        type="number"
                        min={form.rule_type === "REPEAT_ORDER" ? 1 : 0}
                        value={form.min_completed_orders}
                        onChange={(e) => setForm({ ...form, min_completed_orders: e.target.value })}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        Max Completed Orders (Optional Segment Cap)
                      </label>
                      <input
                        type="number"
                        min={form.rule_type === "REPEAT_ORDER" ? 1 : 0}
                        value={form.max_completed_orders}
                        onChange={(e) => setForm({ ...form, max_completed_orders: e.target.value })}
                        placeholder="No upper limit"
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      />
                    </div>
                  </>
                )}
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Start Date &amp; Time *
                  </label>
                  <input
                    type="datetime-local"
                    required
                    value={form.valid_from}
                    onChange={(e) => setForm({ ...form, valid_from: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    End Date &amp; Time *
                  </label>
                  <input
                    type="datetime-local"
                    required
                    value={form.valid_until}
                    onChange={(e) => setForm({ ...form, valid_until: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700">
                <input
                  type="checkbox"
                  checked={form.is_active}
                  onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
                  className="h-4 w-4 rounded border-slate-300 text-brand-600"
                />
                Discount Active
              </label>

              <div className="flex gap-2 border-t border-slate-100 pt-3">
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => setShowForm(false)}
                  className="w-1/3 rounded-xl border border-slate-300 py-2.5 text-xs font-bold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="w-2/3 rounded-xl bg-brand-600 py-2.5 text-xs font-bold text-white hover:bg-brand-700 disabled:opacity-60"
                >
                  {saving ? "Saving..." : editingDiscount ? "Save Changes" : "Create Discount"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
