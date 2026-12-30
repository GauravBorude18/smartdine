import { Search } from "lucide-react";

export default function CategoryTabs({
  categories,
  selectedCategory,
  onSelectCategory,
  search,
  onSearchChange,
  vegOnly,
  onToggleVegOnly,
}) {
  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search dishes, starters, drinks..."
            className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm shadow-sm focus:border-brand-500 focus:outline-none"
          />
        </div>

        <button
          type="button"
          onClick={onToggleVegOnly}
          className={`inline-flex items-center justify-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
            vegOnly
              ? "border-emerald-600 bg-emerald-50 text-emerald-800"
              : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
          }`}
        >
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              vegOnly ? "bg-emerald-600" : "bg-slate-400"
            }`}
          />
          Veg Only
        </button>
      </div>

      <div className="flex gap-2 overflow-x-auto pb-1">
        <button
          type="button"
          onClick={() => onSelectCategory("")}
          className={`whitespace-nowrap rounded-full px-4 py-1.5 text-xs font-semibold transition ${
            selectedCategory === ""
              ? "bg-brand-600 text-white shadow-sm"
              : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
          }`}
        >
          All Items
        </button>

        {categories.map((cat) => (
          <button
            key={cat.id}
            type="button"
            onClick={() => onSelectCategory(cat.id)}
            className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-4 py-1.5 text-xs font-semibold transition ${
              String(selectedCategory) === String(cat.id)
                ? "bg-brand-600 text-white shadow-sm"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {cat.image_url && (
              <img src={cat.image_url} alt={cat.name} className="h-4 w-4 rounded-full object-cover" />
            )}
            {cat.name}
          </button>
        ))}
      </div>
    </div>
  );
}
