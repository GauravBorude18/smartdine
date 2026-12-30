const VARIANT_STYLES = {
  ADMIN: "bg-indigo-100 text-indigo-800 border-indigo-200",
  WAITER: "bg-teal-100 text-teal-800 border-teal-200",
  KITCHEN: "bg-amber-100 text-amber-800 border-amber-200",
  AVAILABLE: "bg-emerald-100 text-emerald-800 border-emerald-200",
  OCCUPIED: "bg-orange-100 text-orange-800 border-orange-200",
  RESERVED: "bg-blue-100 text-blue-800 border-blue-200",
  WAITING_CLEANING: "bg-amber-100 text-amber-900 border-amber-300",
  CLEANING: "bg-cyan-100 text-cyan-800 border-cyan-300",
  INACTIVE: "bg-slate-200 text-slate-600 border-slate-300",
  IN_PROGRESS: "bg-sky-100 text-sky-800 border-sky-200",
  ESCALATED: "bg-rose-100 text-rose-900 border-rose-300",
  RESOLVED: "bg-emerald-100 text-emerald-800 border-emerald-200",
  LOW: "bg-slate-100 text-slate-700 border-slate-200",
  MEDIUM: "bg-amber-100 text-amber-800 border-amber-200",
  HIGH: "bg-orange-100 text-orange-900 border-orange-300",
  CRITICAL: "bg-rose-600 text-white border-rose-700",
  CASH_READY: "bg-emerald-100 text-emerald-800 border-emerald-200",
  ONLINE_PAID: "bg-indigo-100 text-indigo-800 border-indigo-200",
  STILL_PENDING: "bg-amber-100 text-amber-800 border-amber-200",
  ISSUE: "bg-rose-100 text-rose-800 border-rose-200",
  REPLACEMENT_APPROVED: "bg-indigo-100 text-indigo-800 border-indigo-200",
  REFUND_APPROVED: "bg-purple-100 text-purple-800 border-purple-200",
  RESOLVED_MINOR: "bg-emerald-100 text-emerald-800 border-emerald-200",
  PENDING: "bg-yellow-100 text-yellow-800 border-yellow-200",
  ACCEPTED: "bg-blue-100 text-blue-800 border-blue-200",
  PREPARING: "bg-orange-100 text-orange-800 border-orange-200",
  READY: "bg-emerald-100 text-emerald-800 border-emerald-200",
  SERVED: "bg-slate-100 text-slate-700 border-slate-200",
  REJECTED: "bg-rose-100 text-rose-800 border-rose-200",
  CANCELLED: "bg-red-100 text-red-700 border-red-200",
  PAID: "bg-emerald-100 text-emerald-800 border-emerald-200",
  COMPLETED: "bg-emerald-100 text-emerald-800 border-emerald-200",
  PARTIALLY_PAID: "bg-amber-100 text-amber-800 border-amber-200",
  FAILED: "bg-red-100 text-red-700 border-red-200",
  OPEN: "bg-blue-100 text-blue-800 border-blue-200",
  UNPAID: "bg-rose-100 text-rose-800 border-rose-200",
  APPLIED: "bg-amber-100 text-amber-800 border-amber-200",
  REDEEMED: "bg-emerald-100 text-emerald-800 border-emerald-200",
  RELEASED: "bg-slate-200 text-slate-600 border-slate-300",
  ACTIVE: "bg-emerald-100 text-emerald-800 border-emerald-200",
  UNAVAILABLE: "bg-amber-100 text-amber-900 border-amber-300",
  REPLACED: "bg-indigo-100 text-indigo-800 border-indigo-200",
  REFUND_PENDING: "bg-rose-100 text-rose-800 border-rose-300",
  ADDITIONAL_DUE: "bg-amber-100 text-amber-800 border-amber-200",
  SETTLED: "bg-emerald-100 text-emerald-800 border-emerald-200",
  REFUNDED: "bg-purple-100 text-purple-800 border-purple-200",
  NONE: "bg-slate-100 text-slate-600 border-slate-200",
};

export default function StatusBadge({ value }) {
  const style = VARIANT_STYLES[value] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${style}`}>
      {value}
    </span>
  );
}
