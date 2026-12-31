import {
  Check,
  Copy,
  Download,
  Power,
  Printer,
  RefreshCw,
  Trash2,
  Users,
} from "lucide-react";
import { useState } from "react";
import StatusBadge from "../common/StatusBadge";

const TABLE_STATUSES = [
  "AVAILABLE",
  "OCCUPIED",
  "RESERVED",
  "WAITING_CLEANING",
  "CLEANING",
  "INACTIVE",
];

export default function TableQRCard({
  table,
  waiters = [],
  onStatusChange,
  onWaiterChange,
  onToggleActive,
  onRegenerateQR,
  onDownloadQR,
  onPrintQR,
  onDelete,
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(table.qr_url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch (_err) {
      // Clipboard may be unavailable in non-HTTPS contexts.
    }
  };

  return (
    <div
      className={`flex flex-col justify-between rounded-xl border bg-white p-4 shadow-sm transition ${
        table.is_active ? "border-slate-200" : "border-slate-200 bg-slate-50 opacity-80"
      }`}
    >
      <div>
        <div className="mb-3 flex items-start justify-between gap-2">
          <div>
            <h3 className="text-lg font-bold text-slate-900">Table {table.table_number}</h3>
            <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-500">
              <Users className="h-3.5 w-3.5" /> Capacity: {table.capacity} seats
            </p>
            {table.active_customer_name ? (
              <p className="mt-1 inline-flex items-center rounded-md bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200">
                Active Guest: {table.active_customer_name}
              </p>
            ) : (
              table.status === "AVAILABLE" && (
                <p className="mt-1 text-xs font-medium text-emerald-700">
                  Available • Ready for next guest
                </p>
              )
            )}
          </div>
          <StatusBadge value={table.status} />
        </div>

        <div className="mb-2 flex justify-center rounded-lg border border-slate-100 bg-slate-50 p-3">
          {table.qr_code_image_url ? (
            <img
              src={table.qr_code_image_url}
              alt={`QR code for Table ${table.table_number}`}
              className="h-44 w-44 rounded object-contain"
            />
          ) : (
            <div className="flex h-44 w-44 items-center justify-center text-xs text-slate-400">
              QR Not Generated
            </div>
          )}
        </div>

        <p className="mb-3 truncate text-center font-mono text-[11px] text-slate-500" title={table.qr_url}>
          {table.qr_path}
        </p>

        <div className="mb-3">
          <label className="mb-1 block text-xs font-medium text-slate-500">Table Status</label>
          <select
            value={table.status}
            onChange={(e) => onStatusChange(table.id, e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
          >
            {TABLE_STATUSES.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        </div>

        {onWaiterChange && (
          <div className="mb-3">
            <label className="mb-1 block text-xs font-medium text-slate-500">Assigned Waiter</label>
            <select
              value={table.assigned_waiter || ""}
              onChange={(e) => onWaiterChange(table.id, e.target.value)}
              className={`w-full rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                table.assigned_waiter
                  ? "border-teal-300 bg-teal-50/40 text-teal-900"
                  : "border-amber-300 bg-amber-50 text-amber-900"
              }`}
            >
              <option value="">Unassigned (No Waiter Alerts)</option>
              {waiters.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.full_name} (@{w.username})
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2 border-t border-slate-100 pt-3">
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? "Copied" : "Copy Link"}
        </button>

        <button
          type="button"
          onClick={() => onDownloadQR(table)}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-brand-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-brand-700"
        >
          <Download className="h-3.5 w-3.5" />
          Download QR
        </button>

        <button
          type="button"
          onClick={() => onPrintQR(table)}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Printer className="h-3.5 w-3.5" />
          Print QR
        </button>

        <button
          type="button"
          onClick={() => onRegenerateQR(table.id)}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Rotate QR
        </button>

        <button
          type="button"
          onClick={() => onToggleActive(table)}
          className={`inline-flex items-center justify-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
            table.is_active
              ? "border-slate-300 text-slate-700 hover:bg-slate-100"
              : "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
          }`}
        >
          <Power className="h-3.5 w-3.5" />
          {table.is_active ? "Deactivate" : "Activate"}
        </button>

        <button
          type="button"
          onClick={() => onDelete(table)}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-red-200 px-2.5 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Delete
        </button>
      </div>
    </div>
  );
}
