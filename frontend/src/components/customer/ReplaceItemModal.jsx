import { AlertCircle, ArrowRightLeft, CheckCircle2, Search, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { fetchPublicMenu, replaceUnavailableOrderItem } from "../../api/publicApi";
import { formatCurrency } from "../../utils/formatCurrency";

export default function ReplaceItemModal({ target, qrToken, onClose, onReplaced }) {
  const [menuItems, setMenuItems] = useState([]);
  const [loadingMenu, setLoadingMenu] = useState(true);
  const [search, setSearch] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [selectedItem, setSelectedItem] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const loadAvailableMenu = async () => {
    setLoadingMenu(true);
    try {
      const data = await fetchPublicMenu({});
      const list = Array.isArray(data?.items) ? data.items : [];
      setMenuItems(list.filter((m) => m.is_available && m.id !== target?.item?.menu_item));
    } catch (_err) {
      setError("Unable to load currently available menu items.");
    } finally {
      setLoadingMenu(false);
    }
  };

  useEffect(() => {
    if (!target) return;
    setSelectedItem(null);
    setSearch("");
    setVegOnly(false);
    setError("");
    loadAvailableMenu();
  }, [target?.item?.id]);

  const filtered = useMemo(() => {
    return menuItems.filter((m) => {
      if (vegOnly && m.food_type !== "VEG" && m.is_veg !== true) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        if (!m.name.toLowerCase().includes(q) && !(m.category_name || "").toLowerCase().includes(q)) {
          return false;
        }
      }
      return true;
    });
  }, [menuItems, search, vegOnly]);

  if (!target) return null;

  const { order, item } = target;
  const qty = Number(item.quantity || 1);
  const origTotal = Number(item.line_total || 0);
  const newTotal = selectedItem ? Number(selectedItem.price) * qty : null;
  const diff = newTotal !== null ? Number((newTotal - origTotal).toFixed(2)) : 0;

  const handleConfirm = async () => {
    if (!selectedItem || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const resp = await replaceUnavailableOrderItem(
        order.id,
        item.id,
        selectedItem.id,
        qrToken
      );
      onReplaced(resp);
    } catch (err) {
      const data = err?.response?.data;
      const msg =
        data?.replacement_menu_item_id?.[0] ||
        data?.replacement_menu_item_id ||
        data?.detail ||
        "Selected replacement item is no longer available. Please choose another.";
      setError(String(msg));
      setSelectedItem(null);
      await loadAvailableMenu();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
      <div className="flex max-h-[90vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="flex items-start justify-between border-b border-slate-100 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <ArrowRightLeft className="h-5 w-5 text-brand-600" />
            <div>
              <h3 className="text-base font-bold text-slate-900">
                Replace Unavailable Item
              </h3>
              <p className="text-xs text-slate-500">
                Replacing <strong>{qty}x {item.item_name_snapshot}</strong> ({formatCurrency(origTotal)})
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="space-y-3 border-b border-slate-100 bg-slate-50 px-5 py-3">
          {error && (
            <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[180px] flex-1">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search available items..."
                className="w-full rounded-xl border border-slate-300 bg-white py-1.5 pl-9 pr-3 text-xs focus:border-brand-500 focus:outline-none"
              />
            </div>
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700">
              <input
                type="checkbox"
                checked={vegOnly}
                onChange={(e) => setVegOnly(e.target.checked)}
                className="rounded text-emerald-600"
              />
              Veg Only
            </label>
          </div>
        </div>

        <div className="flex-1 space-y-2 overflow-y-auto px-5 py-4">
          {loadingMenu ? (
            <p className="py-8 text-center text-xs text-slate-500">
              Loading currently available menu items...
            </p>
          ) : filtered.length === 0 ? (
            <p className="py-8 text-center text-xs text-slate-500">
              No matching available menu items found. You may cancel the unavailable item instead.
            </p>
          ) : (
            filtered.map((candidate) => {
              const candLine = Number(candidate.price) * qty;
              const candDiff = Number((candLine - origTotal).toFixed(2));
              const isSelected = selectedItem?.id === candidate.id;

              return (
                <button
                  key={candidate.id}
                  type="button"
                  onClick={() => setSelectedItem(candidate)}
                  className={`flex w-full items-center justify-between gap-3 rounded-xl border p-3 text-left transition ${
                    isSelected
                      ? "border-brand-600 bg-brand-50/70 ring-1 ring-brand-600"
                      : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                          candidate.food_type === "VEG" || candidate.is_veg
                            ? "bg-emerald-600"
                            : "bg-rose-600"
                        }`}
                      />
                      <span className="truncate text-sm font-bold text-slate-900">
                        {candidate.name}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {candidate.category_name} • {formatCurrency(candidate.price)} each × {qty}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-sm font-bold text-slate-900">
                      {formatCurrency(candLine)}
                    </p>
                    <p
                      className={`text-[11px] font-semibold ${
                        candDiff > 0
                          ? "text-amber-700"
                          : candDiff < 0
                            ? "text-emerald-700"
                            : "text-slate-500"
                      }`}
                    >
                      {candDiff > 0
                        ? `+${formatCurrency(candDiff)} extra`
                        : candDiff < 0
                          ? `${formatCurrency(Math.abs(candDiff))} lower`
                          : "Same price"}
                    </p>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {selectedItem && (
          <div className="border-t border-slate-200 bg-slate-50 px-5 py-3 text-xs">
            <div className="flex justify-between text-slate-600">
              <span>Original ({qty}x {item.item_name_snapshot})</span>
              <span>{formatCurrency(origTotal)}</span>
            </div>
            <div className="mt-1 flex justify-between font-bold text-slate-900">
              <span>Replacement ({qty}x {selectedItem.name})</span>
              <span>{formatCurrency(newTotal)}</span>
            </div>
            <div className="mt-1.5 rounded-lg bg-white px-2.5 py-1.5 font-semibold">
              {diff > 0 ? (
                <span className="text-amber-800">
                  Additional price difference: +{formatCurrency(diff)} (plus applicable GST). Confirm to proceed.
                </span>
              ) : diff < 0 ? (
                <span className="text-emerald-700">
                  Bill reduced by {formatCurrency(Math.abs(diff))}. Any prepaid excess is flagged for Admin refund review.
                </span>
              ) : (
                <span className="text-slate-700">Same price — no additional charge.</span>
              )}
            </div>
          </div>
        )}

        <div className="flex gap-2 border-t border-slate-100 bg-white px-5 py-4">
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="w-1/2 rounded-xl border border-slate-300 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50"
          >
            Back
          </button>
          <button
            type="button"
            disabled={!selectedItem || submitting}
            onClick={handleConfirm}
            className="inline-flex w-1/2 items-center justify-center gap-1.5 rounded-xl bg-brand-600 py-2.5 text-xs font-bold text-white hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" />
            {submitting
              ? "Confirming..."
              : diff > 0
                ? `Confirm (+${formatCurrency(diff)})`
                : "Confirm Replacement"}
          </button>
        </div>
      </div>
    </div>
  );
}
