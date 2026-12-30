import { Minus, Plus, Search, ShoppingBag, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { fetchPublicMenu, updatePublicOrder } from "../../api/publicApi";
import { formatCurrency } from "../../utils/formatCurrency";

function extractApiError(err) {
  const data = err?.response?.data;
  if (!data) return "Failed to update order. Please try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  if (data.items) return [].concat(data.items)[0];
  return JSON.stringify(data);
}

export default function EditOrderModal({ order, qrToken, onClose, onSaved }) {
  const [editItems, setEditItems] = useState([]);
  const [notes, setNotes] = useState("");
  const [menuItems, setMenuItems] = useState([]);
  const [loadingMenu, setLoadingMenu] = useState(true);
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!order) return;
    setEditItems(
      order.items.map((item) => ({
        menu_item_id: item.menu_item,
        name: item.item_name_snapshot,
        unit_price: Number(item.unit_price_snapshot),
        quantity: item.quantity,
        special_instructions: item.special_instructions || "",
      }))
    );
    setNotes(order.notes || "");
    setError("");
  }, [order]);

  useEffect(() => {
    if (!order) return;
    let active = true;
    const loadMenu = async () => {
      setLoadingMenu(true);
      try {
        const data = await fetchPublicMenu();
        if (active) {
          setMenuItems(Array.isArray(data?.items) ? data.items : []);
        }
      } catch (_err) {
        if (active) setMenuItems([]);
      } finally {
        if (active) setLoadingMenu(false);
      }
    };
    loadMenu();
    return () => {
      active = false;
    };
  }, [order]);

  const filteredMenu = useMemo(() => {
    const q = search.trim().toLowerCase();
    return menuItems.filter(
      (item) =>
        item.is_available &&
        (!q ||
          item.name.toLowerCase().includes(q) ||
          (item.category_name || "").toLowerCase().includes(q))
    );
  }, [menuItems, search]);

  const estimatedSubtotal = useMemo(
    () => editItems.reduce((sum, item) => sum + item.unit_price * item.quantity, 0),
    [editItems]
  );

  if (!order) return null;

  const updateItemQty = (menuItemId, nextQty) => {
    if (nextQty <= 0) {
      setEditItems((prev) => prev.filter((i) => i.menu_item_id !== menuItemId));
      return;
    }
    const clamped = Math.min(50, nextQty);
    setEditItems((prev) =>
      prev.map((i) => (i.menu_item_id === menuItemId ? { ...i, quantity: clamped } : i))
    );
  };

  const updateInstructions = (menuItemId, special_instructions) => {
    setEditItems((prev) =>
      prev.map((i) =>
        i.menu_item_id === menuItemId ? { ...i, special_instructions } : i
      )
    );
  };

  const addMenuItemToOrder = (menuItem) => {
    if (!menuItem.is_available) return;
    setError("");
    setEditItems((prev) => {
      const existing = prev.find((i) => i.menu_item_id === menuItem.id);
      if (existing) {
        return prev.map((i) =>
          i.menu_item_id === menuItem.id
            ? { ...i, quantity: Math.min(50, i.quantity + 1) }
            : i
        );
      }
      return [
        ...prev,
        {
          menu_item_id: menuItem.id,
          name: menuItem.name,
          unit_price: Number(menuItem.price),
          quantity: 1,
          special_instructions: "",
        },
      ];
    });
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (editItems.length === 0) {
      setError("An order must contain at least one item. Close this window and use Cancel Order to cancel the entire order.");
      return;
    }
    if (editItems.some((i) => !i.menu_item_id)) {
      setError("One of the ordered items is no longer on the active menu. Please remove it before saving.");
      return;
    }

    setSaving(true);
    setError("");
    try {
      const updated = await updatePublicOrder(
        order.id,
        {
          notes: notes.trim(),
          items: editItems.map((i) => ({
            menu_item_id: i.menu_item_id,
            quantity: i.quantity,
            special_instructions: i.special_instructions || "",
          })),
        },
        qrToken
      );
      onSaved(updated);
    } catch (err) {
      setError(extractApiError(err));
      if (err?.response?.status === 400) {
        onSaved(null, extractApiError(err));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/60">
      <div className="flex h-full w-full max-w-lg flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <ShoppingBag className="h-5 w-5 text-brand-600" />
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Edit Order {order.order_number}
              </h2>
              <p className="text-xs text-slate-500">
                Table {order.table_number} • Editable while PENDING
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSave} className="flex flex-1 flex-col overflow-hidden">
          <div className="flex-1 space-y-5 overflow-y-auto p-5">
            {error && (
              <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
                {error}
              </div>
            )}

            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  Order Items ({editItems.length})
                </h3>
                <span className="text-xs font-semibold text-slate-500">
                  Est. {formatCurrency(estimatedSubtotal)}
                </span>
              </div>

              {editItems.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-300 p-4 text-center text-xs text-slate-500">
                  No items left in this order. Add an item below or cancel the order.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {editItems.map((item) => (
                    <div
                      key={item.menu_item_id}
                      className="space-y-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="text-sm font-semibold text-slate-900">{item.name}</p>
                          <p className="text-xs text-slate-500">
                            {formatCurrency(item.unit_price)} × {item.quantity} ={" "}
                            <strong className="text-slate-800">
                              {formatCurrency(item.unit_price * item.quantity)}
                            </strong>
                          </p>
                        </div>

                        <div className="flex items-center gap-2">
                          <div className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-1.5 py-0.5">
                            <button
                              type="button"
                              aria-label={`Decrease quantity for ${item.name}`}
                              onClick={() => updateItemQty(item.menu_item_id, item.quantity - 1)}
                              className="p-0.5 text-slate-600 hover:text-brand-700"
                            >
                              <Minus className="h-3.5 w-3.5" />
                            </button>
                            <span className="min-w-[1.25rem] text-center text-xs font-bold">
                              {item.quantity}
                            </span>
                            <button
                              type="button"
                              aria-label={`Increase quantity for ${item.name}`}
                              onClick={() => updateItemQty(item.menu_item_id, item.quantity + 1)}
                              className="p-0.5 text-slate-600 hover:text-brand-700"
                            >
                              <Plus className="h-3.5 w-3.5" />
                            </button>
                          </div>
                          <button
                            type="button"
                            aria-label={`Remove ${item.name}`}
                            onClick={() => updateItemQty(item.menu_item_id, 0)}
                            className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </div>

                      <input
                        type="text"
                        value={item.special_instructions}
                        onChange={(e) => updateInstructions(item.menu_item_id, e.target.value)}
                        placeholder="Special instructions (optional)"
                        className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs focus:border-brand-500 focus:outline-none"
                      />
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="space-y-3 border-t border-slate-200 pt-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                Add More Menu Items
              </h3>

              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search available dishes to add..."
                  className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-xs focus:border-brand-500 focus:outline-none"
                />
              </div>

              {loadingMenu ? (
                <p className="text-xs text-slate-400">Loading available menu items...</p>
              ) : filteredMenu.length === 0 ? (
                <p className="text-xs text-slate-400">No matching available dishes found.</p>
              ) : (
                <div className="max-h-52 space-y-2 overflow-y-auto pr-1">
                  {filteredMenu.map((mi) => {
                    const existingQty =
                      editItems.find((i) => i.menu_item_id === mi.id)?.quantity || 0;
                    return (
                      <div
                        key={mi.id}
                        className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs"
                      >
                        <div>
                          <p className="font-semibold text-slate-800">{mi.name}</p>
                          <p className="text-slate-500">
                            {mi.category_name} • {formatCurrency(mi.price)}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => addMenuItemToOrder(mi)}
                          className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-2.5 py-1.5 font-semibold text-white hover:bg-brand-700"
                        >
                          <Plus className="h-3.5 w-3.5" />
                          {existingQty > 0 ? `Add (${existingQty})` : "Add"}
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            <section className="space-y-1.5 border-t border-slate-200 pt-4">
              <label className="block text-xs font-bold uppercase tracking-wide text-slate-500">
                Kitchen Order Notes
              </label>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Notes for the entire order..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-brand-500 focus:outline-none"
              />
            </section>
          </div>

          <div className="space-y-3 border-t border-slate-200 bg-slate-50 p-5">
            <div className="flex items-center justify-between text-sm font-bold text-slate-900">
              <span>Estimated Total</span>
              <span>{formatCurrency(estimatedSubtotal)}</span>
            </div>
            <p className="text-[11px] text-slate-500">
              Changes save to {order.order_number} and totals are recalculated on the backend.
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={onClose}
                className="w-1/3 rounded-xl border border-slate-300 bg-white py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="w-2/3 rounded-xl bg-brand-600 py-2.5 text-xs font-bold text-white hover:bg-brand-700 disabled:opacity-60"
              >
                {saving ? "Saving Changes..." : "Save Order Changes"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
