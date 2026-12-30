import {
  BarChart3,
  Download,
  FileSpreadsheet,
  FileText,
  IndianRupee,
  TicketCheck,
  TicketMinus,
  TicketPercent,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  downloadCouponAnalyticsReport,
  fetchCouponAnalytics,
} from "../../api/discountsApi";
import { formatCurrency } from "../../utils/formatCurrency";
import Loader from "../common/Loader";
import StatusBadge from "../common/StatusBadge";

const PERIOD_OPTIONS = [
  { key: "daily", label: "Daily" },
  { key: "weekly", label: "Weekly" },
  { key: "monthly", label: "Monthly" },
  { key: "all", label: "All Time" },
];

export default function CouponAnalyticsPanel({
  discountId = null,
  compact = false,
  showManageLink = false,
}) {
  const [period, setPeriod] = useState("all");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState("");
  const [error, setError] = useState("");

  const loadAnalytics = async (selectedPeriod = period) => {
    setLoading(true);
    try {
      const data = await fetchCouponAnalytics({
        period: selectedPeriod,
        discountId,
      });
      setReport(data);
      setError("");
    } catch (err) {
      setError(
        err?.response?.data?.detail || "Unable to load coupon analytics from server."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAnalytics(period);
  }, [period, discountId]);

  const handleExport = async (fmt) => {
    setExporting(fmt);
    setError("");
    try {
      await downloadCouponAnalyticsReport({
        format: fmt,
        period,
        discountId,
      });
    } catch (err) {
      setError(err?.response?.data?.detail || `Failed to export ${fmt.toUpperCase()} report.`);
    } finally {
      setExporting("");
    }
  };

  const summary = report?.summary || {
    total_coupons: 0,
    active_coupons: 0,
    used_coupons: 0,
    unused_coupons: 0,
    completed_usage_count: 0,
    total_discount_amount: "0.00",
  };
  const usageRows = report?.usage_history || [];
  const visibleRows = compact ? usageRows.slice(0, 5) : usageRows;
  const breakdownRows = report?.breakdown_by_coupon || [];

  return (
    <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
            <BarChart3 className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Coupon Analytics &amp; Reports
            </h2>
            <p className="text-xs text-slate-500">
              MySQL-backed metrics counting only successfully PAID orders
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
            {PERIOD_OPTIONS.map((opt) => (
              <button
                key={opt.key}
                type="button"
                onClick={() => setPeriod(opt.key)}
                className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
                  period === opt.key
                    ? "bg-brand-600 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            disabled={Boolean(exporting) || loading}
            onClick={() => handleExport("pdf")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
          >
            <FileText className="h-3.5 w-3.5" />
            {exporting === "pdf" ? "Exporting..." : "Export PDF"}
          </button>

          <button
            type="button"
            disabled={Boolean(exporting) || loading}
            onClick={() => handleExport("excel")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 disabled:opacity-60"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            {exporting === "excel" ? "Exporting..." : "Export Excel"}
          </button>

          {showManageLink && (
            <Link
              to="/admin/discounts?tab=analytics"
              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              Full Report
            </Link>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
          {error}
        </div>
      )}

      {loading && !report ? (
        <Loader label="Loading coupon analytics..." />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Total Coupons</span>
                <TicketPercent className="h-4 w-4 text-slate-400" />
              </div>
              <p className="mt-1 text-xl font-bold text-slate-900">
                {summary.total_coupons}
              </p>
            </div>

            <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
              <div className="flex items-center justify-between text-xs text-emerald-700">
                <span>Active Coupons</span>
                <TicketCheck className="h-4 w-4 text-emerald-600" />
              </div>
              <p className="mt-1 text-xl font-bold text-emerald-900">
                {summary.active_coupons}
              </p>
            </div>

            <div className="rounded-lg border border-indigo-200 bg-indigo-50/60 p-3">
              <div className="flex items-center justify-between text-xs text-indigo-700">
                <span>Used Coupons</span>
                <TicketCheck className="h-4 w-4 text-indigo-600" />
              </div>
              <p className="mt-1 text-xl font-bold text-indigo-900">
                {summary.used_coupons}
              </p>
            </div>

            <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3">
              <div className="flex items-center justify-between text-xs text-amber-700">
                <span>Unused Coupons</span>
                <TicketMinus className="h-4 w-4 text-amber-600" />
              </div>
              <p className="mt-1 text-xl font-bold text-amber-900">
                {summary.unused_coupons}
              </p>
            </div>

            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Paid Redemptions</span>
                <BarChart3 className="h-4 w-4 text-slate-400" />
              </div>
              <p className="mt-1 text-xl font-bold text-slate-900">
                {summary.completed_usage_count}
              </p>
            </div>

            <div className="rounded-lg border border-brand-200 bg-brand-50/60 p-3">
              <div className="flex items-center justify-between text-xs text-brand-700">
                <span>Total Discount Given</span>
                <IndianRupee className="h-4 w-4 text-brand-600" />
              </div>
              <p className="mt-1 text-xl font-bold text-brand-900">
                {formatCurrency(summary.total_discount_amount)}
              </p>
            </div>
          </div>

          {!compact && breakdownRows.length > 0 && (
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3.5">
              <h3 className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-600">
                Performance by Coupon / Offer ({period.toUpperCase()})
              </h3>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {breakdownRows.map((b) => (
                  <div
                    key={b.id}
                    className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs"
                  >
                    <div>
                      <p className="font-mono font-bold text-slate-900">
                        {b.coupon_code}
                      </p>
                      <p className="text-[11px] text-slate-500">
                        {b.name} • {b.is_active ? "Active" : "Inactive"}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="font-bold text-emerald-700">
                        {formatCurrency(b.total_discount_amount)}
                      </p>
                      <p className="text-[11px] text-slate-500">
                        {b.completed_usage_count} paid order
                        {b.completed_usage_count === 1 ? "" : "s"}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-600">
                Completed Paid Coupon Usage History ({usageRows.length})
              </h3>
              {compact && usageRows.length > 5 && (
                <Link
                  to="/admin/discounts?tab=analytics"
                  className="text-xs font-semibold text-brand-600 hover:underline"
                >
                  View all {usageRows.length} records
                </Link>
              )}
            </div>

            {visibleRows.length === 0 ? (
              <p className="rounded-lg border border-dashed border-slate-200 py-6 text-center text-xs text-slate-400">
                No successfully paid coupon usage records found for this time period.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 uppercase text-slate-500">
                      <th className="py-2 pr-3">Coupon Code</th>
                      <th className="py-2 pr-3">Customer Name</th>
                      <th className="py-2 pr-3">Customer Mobile</th>
                      <th className="py-2 pr-3">Order Number</th>
                      <th className="py-2 pr-3">Discount Amount</th>
                      <th className="py-2 pr-3">Payment Status</th>
                      <th className="py-2">Usage Date</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {visibleRows.map((row) => (
                      <tr key={row.id}>
                        <td className="py-2.5 pr-3">
                          <p className="font-mono font-bold text-indigo-700">
                            {row.coupon_code}
                          </p>
                          {row.promo_code && (
                            <p className="text-[11px] text-slate-500">
                              {row.discount_name}
                            </p>
                          )}
                        </td>
                        <td className="py-2.5 pr-3 font-semibold text-slate-900">
                          {row.customer_name}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-slate-600">
                          {row.customer_mobile}
                        </td>
                        <td className="py-2.5 pr-3">
                          <p className="font-mono font-semibold text-slate-800">
                            {row.order_number}
                          </p>
                          <p className="text-[11px] text-slate-400">
                            Table {row.table_number}
                          </p>
                        </td>
                        <td className="py-2.5 pr-3 font-bold text-emerald-700">
                          -{formatCurrency(row.discount_amount)}
                        </td>
                        <td className="py-2.5 pr-3">
                          <StatusBadge value={row.payment_status} />
                        </td>
                        <td className="py-2.5 text-slate-500">
                          {row.usage_date
                            ? new Date(row.usage_date).toLocaleString()
                            : "-"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
