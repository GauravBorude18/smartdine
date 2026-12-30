import { Award, CheckCircle2, Coins, Save, Settings } from "lucide-react";
import { useEffect, useState } from "react";
import {
  fetchAdminDiscounts,
  fetchRewardAnalytics,
  fetchRewardConfig,
  updateRewardConfig,
} from "../../api/discountsApi";
import { formatCurrency } from "../../utils/formatCurrency";
import Loader from "../common/Loader";

const PERIODS = [
  { key: "daily", label: "Daily" },
  { key: "weekly", label: "Weekly" },
  { key: "monthly", label: "Monthly" },
  { key: "all", label: "All Time" },
];

export default function RewardProgramPanel() {
  const [period, setPeriod] = useState("all");
  const [configForm, setConfigForm] = useState(null);
  const [discountsList, setDiscountsList] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState("");
  const [error, setError] = useState("");

  const loadAll = async (selectedPeriod = period) => {
    setLoading(true);
    try {
      const [cfg, ana, discList] = await Promise.all([
        fetchRewardConfig(),
        fetchRewardAnalytics({ period: selectedPeriod }),
        fetchAdminDiscounts().catch(() => []),
      ]);
      setDiscountsList(Array.isArray(discList) ? discList : []);
      setConfigForm({
        is_enabled: Boolean(cfg.is_enabled),
        points_per_100_rupees: String(cfg.points_per_100_rupees ?? "5.00"),
        point_value_rupees: String(cfg.point_value_rupees ?? "1.00"),
        min_redemption_points: String(cfg.min_redemption_points ?? 50),
        max_redemption_points_per_order:
          cfg.max_redemption_points_per_order !== null &&
          cfg.max_redemption_points_per_order !== undefined
            ? String(cfg.max_redemption_points_per_order)
            : "",
        reward_expiry_days:
          cfg.reward_expiry_days !== null && cfg.reward_expiry_days !== undefined
            ? String(cfg.reward_expiry_days)
            : "",
        allow_stacking_with_coupons: Boolean(cfg.allow_stacking_with_coupons),
        guest_conversion_title: cfg.guest_conversion_title || "🎉 Unlock Exclusive Benefits!",
        guest_conversion_message:
          cfg.guest_conversion_message ||
          "Order as a registered customer and enjoy special discounts on your next order!",
        featured_conversion_discount: cfg.featured_conversion_discount
          ? String(cfg.featured_conversion_discount)
          : "",
      });
      setAnalytics(ana);
      setError("");
    } catch (err) {
      setError(err?.response?.data?.detail || "Unable to load reward program data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll(period);
  }, [period]);

  const handleSaveConfig = async (e) => {
    e.preventDefault();
    if (!configForm) return;
    setSaving(true);
    setSuccess("");
    setError("");
    try {
      await updateRewardConfig({
        is_enabled: configForm.is_enabled,
        points_per_100_rupees: configForm.points_per_100_rupees,
        point_value_rupees: configForm.point_value_rupees,
        min_redemption_points: Number(configForm.min_redemption_points || 0),
        max_redemption_points_per_order: configForm.max_redemption_points_per_order
          ? Number(configForm.max_redemption_points_per_order)
          : null,
        reward_expiry_days: configForm.reward_expiry_days
          ? Number(configForm.reward_expiry_days)
          : null,
        allow_stacking_with_coupons: configForm.allow_stacking_with_coupons,
        guest_conversion_title: configForm.guest_conversion_title.trim(),
        guest_conversion_message: configForm.guest_conversion_message.trim(),
        featured_conversion_discount: configForm.featured_conversion_discount
          ? Number(configForm.featured_conversion_discount)
          : null,
      });
      setSuccess("Reward points configuration saved successfully.");
      await loadAll(period);
    } catch (err) {
      const data = err?.response?.data;
      const firstKey = data && typeof data === "object" ? Object.keys(data)[0] : null;
      setError(
        firstKey ? `${firstKey}: ${[].concat(data[firstKey])[0]}` : "Failed to update settings."
      );
    } finally {
      setSaving(false);
    }
  };

  if (loading && !analytics) {
    return <Loader label="Loading Reward Points System..." />;
  }

  const summary = analytics?.summary || {};
  const txs = analytics?.transactions || [];

  return (
    <div className="space-y-6">
      {success && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">
          <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          <span>{success}</span>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
          {error}
        </div>
      )}

      {configForm && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <Settings className="h-5 w-5 text-brand-600" />
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  Reward Points Program Configuration
                </h3>
                <p className="text-xs text-slate-500">
                  Control earning ratio, point-to-rupee value, caps, expiry, and coupon stacking
                </p>
              </div>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-bold text-slate-700">
              <input
                type="checkbox"
                checked={configForm.is_enabled}
                onChange={(e) => setConfigForm({ ...configForm, is_enabled: e.target.checked })}
                className="h-4 w-4 rounded text-brand-600"
              />
              Rewards Enabled
            </label>
          </div>

          <form onSubmit={handleSaveConfig} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Points Earned per ₹100 *
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  required
                  value={configForm.points_per_100_rupees}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, points_per_100_rupees: e.target.value })
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  1 Point Value (₹) *
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  value={configForm.point_value_rupees}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, point_value_rupees: e.target.value })
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Min Redemption (pts) *
                </label>
                <input
                  type="number"
                  min="0"
                  required
                  value={configForm.min_redemption_points}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, min_redemption_points: e.target.value })
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Max Redemption / Order (pts)
                </label>
                <input
                  type="number"
                  min="0"
                  placeholder="Unlimited"
                  value={configForm.max_redemption_points_per_order}
                  onChange={(e) =>
                    setConfigForm({
                      ...configForm,
                      max_redemption_points_per_order: e.target.value,
                    })
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Expiry (Days, optional)
                </label>
                <input
                  type="number"
                  min="1"
                  placeholder="No expiry"
                  value={configForm.reward_expiry_days}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, reward_expiry_days: e.target.value })
                  }
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div className="space-y-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-4">
              <div>
                <h4 className="text-xs font-bold text-indigo-950">
                  Guest-to-Registered Conversion Banner Configuration
                </h4>
                <p className="text-[11px] text-slate-500">
                  Customize the promotional message and choose which Admin-approved active discount rule is highlighted on the Guest selection screen (percentage/fixed value, min bill, validity &amp; eligibility come from the selected Discount).
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Promotional Title *
                  </label>
                  <input
                    type="text"
                    required
                    value={configForm.guest_conversion_title}
                    onChange={(e) =>
                      setConfigForm({ ...configForm, guest_conversion_title: e.target.value })
                    }
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Approved Conversion Discount Offer
                  </label>
                  <select
                    value={configForm.featured_conversion_discount}
                    onChange={(e) =>
                      setConfigForm({
                        ...configForm,
                        featured_conversion_discount: e.target.value,
                      })
                    }
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="">
                      Auto (highlight active 1st/2nd order offer if configured, else general message)
                    </option>
                    {discountsList.map((d) => (
                      <option key={d.id} value={String(d.id)}>
                        {d.name} ({d.discount_type === "PERCENTAGE" ? `${d.discount_value}%` : `₹${d.discount_value}`}
                        {d.is_active ? " - Active" : " - Inactive"})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Promotional Conversion Message *
                </label>
                <textarea
                  rows={2}
                  required
                  value={configForm.guest_conversion_message}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, guest_conversion_message: e.target.value })
                  }
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-700">
                <input
                  type="checkbox"
                  checked={configForm.allow_stacking_with_coupons}
                  onChange={(e) =>
                    setConfigForm({
                      ...configForm,
                      allow_stacking_with_coupons: e.target.checked,
                    })
                  }
                  className="h-4 w-4 rounded text-brand-600"
                />
                Allow stacking reward points with coupons / automatic discounts
              </label>

              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2 text-xs font-bold text-white hover:bg-brand-700 disabled:opacity-60"
              >
                <Save className="h-4 w-4" />
                {saving ? "Saving..." : "Save Reward Settings"}
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <Award className="h-5 w-5 text-amber-600" />
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Reward Analytics &amp; Customer Ledger
              </h3>
              <p className="text-xs text-slate-500">
                Points awarded only after verified payment; pending/unpaid/cancelled excluded
              </p>
            </div>
          </div>

          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
            {PERIODS.map((p) => (
              <button
                key={p.key}
                type="button"
                onClick={() => setPeriod(p.key)}
                className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                  period === p.key
                    ? "bg-brand-600 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
            <p className="text-xs text-emerald-700">Points Earned</p>
            <p className="mt-1 text-xl font-bold text-emerald-900">
              {summary.total_earned_points ?? 0}
            </p>
          </div>
          <div className="rounded-lg border border-indigo-200 bg-indigo-50/60 p-3">
            <p className="text-xs text-indigo-700">Points Redeemed</p>
            <p className="mt-1 text-xl font-bold text-indigo-900">
              {summary.total_redeemed_points ?? 0}
            </p>
          </div>
          <div className="rounded-lg border border-rose-200 bg-rose-50/60 p-3">
            <p className="text-xs text-rose-700">Points Expired</p>
            <p className="mt-1 text-xl font-bold text-rose-900">
              {summary.total_expired_points ?? 0}
            </p>
          </div>
          <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3">
            <p className="text-xs text-amber-700">Outstanding Points</p>
            <p className="mt-1 flex items-center gap-1 text-xl font-bold text-amber-900">
              <Coins className="h-4 w-4" />
              {summary.outstanding_points_liability ?? 0}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p className="text-xs text-slate-500">Redeemed Value</p>
            <p className="mt-1 text-xl font-bold text-slate-900">
              {formatCurrency(summary.total_redeemed_rupee_value || 0)}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p className="text-xs text-slate-500">Reward Members</p>
            <p className="mt-1 text-xl font-bold text-slate-900">
              {summary.participating_customers ?? 0}
            </p>
          </div>
        </div>

        {txs.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-200 py-8 text-center text-xs text-slate-400">
            No reward point transactions recorded in this period yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase text-slate-500">
                  <th className="py-2 pr-3">Customer</th>
                  <th className="py-2 pr-3">Mobile</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Points</th>
                  <th className="py-2 pr-3">Rupee Value</th>
                  <th className="py-2 pr-3">Order / Invoice</th>
                  <th className="py-2">Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {txs.map((tx) => (
                  <tr key={tx.id}>
                    <td className="py-2.5 pr-3 font-semibold text-slate-900">
                      {tx.customer_name}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-600">
                      {tx.customer_mobile}
                    </td>
                    <td className="py-2.5 pr-3 font-bold text-slate-700">
                      {tx.transaction_type}
                    </td>
                    <td
                      className={`py-2.5 pr-3 font-bold ${
                        tx.points_delta >= 0 ? "text-emerald-700" : "text-rose-700"
                      }`}
                    >
                      {tx.points_delta >= 0 ? `+${tx.points_delta}` : tx.points_delta}
                    </td>
                    <td className="py-2.5 pr-3">{formatCurrency(tx.rupee_value)}</td>
                    <td className="py-2.5 pr-3 font-mono text-slate-600">
                      {tx.invoice_number || tx.order_number || "-"}
                    </td>
                    <td className="py-2.5 text-slate-500">
                      {new Date(tx.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
