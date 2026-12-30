import { Clock, Minus, Plus, Utensils } from "lucide-react";
import { formatCurrency } from "../../utils/formatCurrency";

export default function MenuCard({
  item,
  quantity = 0,
  onAdd,
  onUpdateQuantity,
  showOrderControls = false,
}) {
  const unavailable = !item.is_available;
  const isVeg = item.food_type ? item.food_type === "VEG" : item.is_veg !== false;
  const prepTime = item.preparation_time ?? item.prep_time_mins ?? 15;

  return (
    <div
      className={`flex flex-col justify-between overflow-hidden rounded-2xl border bg-white shadow-sm transition ${
        unavailable ? "border-slate-200 opacity-70" : "border-slate-200 hover:border-brand-300"
      }`}
    >
      <div>
        <div className="relative h-40 bg-slate-100">
          {item.image_url ? (
            <img
              src={item.image_url}
              alt={item.name}
              className={`h-full w-full object-cover ${unavailable ? "grayscale" : ""}`}
            />
          ) : (
            <div className="flex h-full items-center justify-center text-slate-300">
              <Utensils className="h-9 w-9" />
            </div>
          )}

          <span
            className={`absolute left-2.5 top-2.5 rounded-md px-2 py-0.5 text-[10px] font-bold ${
              isVeg ? "bg-emerald-600 text-white" : "bg-red-600 text-white"
            }`}
          >
            {isVeg ? "VEG" : "NON-VEG"}
          </span>

          {unavailable && (
            <div className="absolute inset-0 flex items-center justify-center bg-slate-900/50">
              <span className="rounded-full bg-rose-600 px-3 py-1 text-xs font-bold text-white">
                Currently Unavailable
              </span>
            </div>
          )}
        </div>

        <div className="p-3.5">
          <div className="flex items-start justify-between gap-2">
            <div>
              {item.category_name && (
                <p className="text-[11px] font-semibold uppercase tracking-wide text-brand-600">
                  {item.category_name}
                </p>
              )}
              <h3 className="text-sm font-bold text-slate-900 sm:text-base">{item.name}</h3>
            </div>
            <span className="whitespace-nowrap text-sm font-bold text-slate-900">
              {formatCurrency(item.price)}
            </span>
          </div>

          {item.description && (
            <p className="mt-1 line-clamp-2 text-xs text-slate-500">{item.description}</p>
          )}
        </div>
      </div>

      <div className="flex items-center justify-between border-t border-slate-100 px-3.5 py-2.5">
        <span className="flex items-center gap-1 text-xs text-slate-400">
          <Clock className="h-3.5 w-3.5" /> ~{prepTime} mins
        </span>

        {!showOrderControls ? (
          <span className={`text-xs font-semibold ${isVeg ? "text-emerald-700" : "text-red-700"}`}>
            {isVeg ? "VEG" : "NON-VEG"}
          </span>
        ) : unavailable ? (
          <span className="text-xs font-semibold text-rose-600">Unavailable</span>
        ) : quantity > 0 ? (
          <div className="inline-flex items-center gap-2 rounded-lg border border-brand-200 bg-brand-50 px-1.5 py-1">
            <button
              type="button"
              onClick={() => onUpdateQuantity(item.id, quantity - 1)}
              className="rounded p-1 text-brand-700 hover:bg-brand-100"
            >
              <Minus className="h-3.5 w-3.5" />
            </button>
            <span className="min-w-[1.25rem] text-center text-xs font-bold text-brand-900">
              {quantity}
            </span>
            <button
              type="button"
              onClick={() => onUpdateQuantity(item.id, quantity + 1)}
              className="rounded p-1 text-brand-700 hover:bg-brand-100"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => onAdd(item)}
            className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700"
          >
            <Plus className="h-3.5 w-3.5" /> Add to Cart
          </button>
        )}
      </div>
    </div>
  );
}
