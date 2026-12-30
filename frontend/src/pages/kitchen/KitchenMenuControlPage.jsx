import { useEffect, useState } from "react";
import { fetchMenuItems, toggleMenuItemAvailability } from "../../api/menuApi";
import Loader from "../../components/common/Loader";
import Navbar from "../../components/common/Navbar";
import { formatCurrency } from "../../utils/formatCurrency";

export default function KitchenMenuControlPage() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  const loadItems = async () => {
    try {
      const data = await fetchMenuItems();
      setItems(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadItems();
  }, []);

  const handleToggle = async (item) => {
    const updated = await toggleMenuItemAvailability(item.id, !item.is_available);
    setItems((prev) =>
      prev.map((row) => (row.id === item.id ? { ...row, is_available: updated.is_available } : row))
    );
  };

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100">
      <Navbar title="Kitchen Item Availability" />

      <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6">
        <h2 className="mb-4 text-lg font-bold">Mark Food Items Available / Unavailable</h2>
        {loading ? (
          <Loader label="Loading menu items..." />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {items.map((item) => (
              <div
                key={item.id}
                className="flex items-center justify-between rounded-xl border border-slate-700 bg-slate-800 p-4"
              >
                <div>
                  <p className="text-xs text-amber-400">{item.category_name}</p>
                  <p className="font-semibold text-white">{item.name}</p>
                  <p className="text-xs text-slate-400">{formatCurrency(item.price)}</p>
                </div>

                <button
                  type="button"
                  onClick={() => handleToggle(item)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                    item.is_available
                      ? "bg-emerald-600 text-white hover:bg-emerald-500"
                      : "bg-rose-600 text-white hover:bg-rose-500"
                  }`}
                >
                  {item.is_available ? "Available" : "Unavailable"}
                </button>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
