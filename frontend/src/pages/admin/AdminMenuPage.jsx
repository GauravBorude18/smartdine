import {
  CheckCircle2,
  Clock,
  FolderOpen,
  Layers,
  Pencil,
  Plus,
  Power,
  Search,
  Trash2,
  Utensils,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  createCategory,
  createMenuItem,
  deleteCategory,
  deleteMenuItem,
  fetchCategories,
  fetchMenuItems,
  toggleMenuItemAvailability,
  updateCategory,
  updateMenuItem,
} from "../../api/menuApi";
import CategoryFormModal from "../../components/admin/CategoryFormModal";
import MenuFormModal from "../../components/admin/MenuFormModal";
import Loader from "../../components/common/Loader";
import Navbar from "../../components/common/Navbar";
import { formatCurrency } from "../../utils/formatCurrency";

export default function AdminMenuPage() {
  const [activeTab, setActiveTab] = useState("CATEGORIES");
  const [categories, setCategories] = useState([]);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  const [selectedCategory, setSelectedCategory] = useState("");
  const [foodTypeFilter, setFoodTypeFilter] = useState("");
  const [search, setSearch] = useState("");

  const [categoryModalOpen, setCategoryModalOpen] = useState(false);
  const [editingCategory, setEditingCategory] = useState(null);

  const [itemModalOpen, setItemModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState(null);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const notifySuccess = (msg) => {
    setError("");
    setSuccess(msg);
    setTimeout(() => setSuccess(""), 3500);
  };

  const extractError = (err, fallback) => {
    const data = err.response?.data;
    if (!data) return fallback;
    if (typeof data === "string") return data;
    return data.detail || JSON.stringify(data);
  };

  const loadData = async () => {
    try {
      const [catData, itemData] = await Promise.all([
        fetchCategories(),
        fetchMenuItems({
          ...(selectedCategory ? { category: selectedCategory } : {}),
          ...(foodTypeFilter ? { food_type: foodTypeFilter } : {}),
          ...(search.trim() ? { search: search.trim() } : {}),
        }),
      ]);
      setCategories(catData);
      setItems(itemData);
    } catch (err) {
      setError(extractError(err, "Failed to load menu data."));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [selectedCategory, foodTypeFilter]);

  const handleSearch = (e) => {
    e.preventDefault();
    loadData();
  };

  const handleSaveCategory = async (formData, categoryId) => {
    if (categoryId) {
      await updateCategory(categoryId, formData);
      notifySuccess("Category updated successfully.");
    } else {
      await createCategory(formData);
      notifySuccess("Category created successfully.");
    }
    await loadData();
  };

  const handleToggleCategoryActive = async (cat) => {
    setError("");
    try {
      await updateCategory(cat.id, { is_active: !cat.is_active });
      await loadData();
      notifySuccess(`Category "${cat.name}" ${!cat.is_active ? "activated" : "deactivated"}.`);
    } catch (err) {
      setError(extractError(err, "Unable to update category status."));
    }
  };

  const handleDeleteCategory = async (cat) => {
    if (!window.confirm(`Delete category "${cat.name}"?`)) return;
    setError("");
    try {
      await deleteCategory(cat.id);
      if (String(selectedCategory) === String(cat.id)) {
        setSelectedCategory("");
      }
      await loadData();
      notifySuccess(`Category "${cat.name}" deleted.`);
    } catch (err) {
      setError(extractError(err, "Unable to delete category."));
    }
  };

  const handleSaveItem = async (formData, itemId) => {
    if (itemId) {
      await updateMenuItem(itemId, formData);
      notifySuccess("Food item updated successfully.");
    } else {
      await createMenuItem(formData);
      notifySuccess("Food item created successfully.");
    }
    await loadData();
  };

  const handleDeleteItem = async (item) => {
    if (!window.confirm(`Delete "${item.name}" from the menu?`)) return;
    setError("");
    try {
      await deleteMenuItem(item.id);
      await loadData();
      notifySuccess(`"${item.name}" deleted.`);
    } catch (err) {
      setError(extractError(err, "Unable to delete food item."));
    }
  };

  const handleToggleAvailability = async (item) => {
    setError("");
    try {
      await toggleMenuItemAvailability(item.id, !item.is_available);
      await loadData();
      notifySuccess(`"${item.name}" marked ${!item.is_available ? "Available" : "Unavailable"}.`);
    } catch (err) {
      setError(extractError(err, "Unable to toggle availability."));
    }
  };

  const activeCategoryCount = categories.filter((c) => c.is_active).length;

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar title="Menu Management" />

      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm">
            <button
              type="button"
              onClick={() => setActiveTab("CATEGORIES")}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition ${
                activeTab === "CATEGORIES"
                  ? "bg-brand-600 text-white shadow-sm"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Layers className="h-4 w-4" />
              Categories ({categories.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("FOOD_ITEMS")}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition ${
                activeTab === "FOOD_ITEMS"
                  ? "bg-brand-600 text-white shadow-sm"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Utensils className="h-4 w-4" />
              Food Items ({items.length})
            </button>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                setEditingCategory(null);
                setCategoryModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-brand-200 bg-white px-4 py-2 text-sm font-semibold text-brand-700 hover:bg-brand-50"
            >
              <Plus className="h-4 w-4" />
              Add Category
            </button>
            <button
              type="button"
              onClick={() => {
                setEditingItem(null);
                setItemModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-brand-700"
            >
              <Plus className="h-4 w-4" />
              Add Food Item
            </button>
          </div>
        </div>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
            {error}
          </div>
        )}

        {success && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">
            <CheckCircle2 className="h-4 w-4" />
            {success}
          </div>
        )}

        {loading ? (
          <Loader label="Loading categories and food items..." />
        ) : activeTab === "CATEGORIES" ? (
          <section className="space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-slate-900">All Categories</h2>
              <button
                type="button"
                onClick={() => {
                  setEditingCategory(null);
                  setCategoryModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-brand-700"
              >
                <Plus className="h-4 w-4" />
                Add Category
              </button>
            </div>

            {categories.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
                <FolderOpen className="mx-auto mb-2 h-8 w-8 text-slate-300" />
                <p className="text-sm font-semibold text-slate-700">No categories created yet</p>
                <p className="mt-1 text-xs text-slate-500">
                  Create your first category (e.g. Starters, Main Course, Beverages) to organize your menu.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setEditingCategory(null);
                    setCategoryModalOpen(true);
                  }}
                  className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700"
                >
                  <Plus className="h-4 w-4" />
                  Add Category
                </button>
              </div>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {categories.map((cat) => (
                  <div
                    key={cat.id}
                    className={`flex flex-col justify-between overflow-hidden rounded-xl border bg-white shadow-sm ${
                      cat.is_active ? "border-slate-200" : "border-slate-200 opacity-75"
                    }`}
                  >
                    <div>
                      <div className="relative h-32 bg-slate-100">
                        {cat.image_url ? (
                          <img
                            src={cat.image_url}
                            alt={cat.name}
                            className="h-full w-full object-cover"
                          />
                        ) : (
                          <div className="flex h-full items-center justify-center text-slate-300">
                            <Layers className="h-8 w-8" />
                          </div>
                        )}
                        <span
                          className={`absolute right-2.5 top-2.5 rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                            cat.is_active
                              ? "bg-emerald-600 text-white"
                              : "bg-slate-600 text-white"
                          }`}
                        >
                          {cat.is_active ? "Active" : "Inactive"}
                        </span>
                      </div>

                      <div className="p-4">
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="font-bold text-slate-900">{cat.name}</h3>
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                            Order #{cat.display_order}
                          </span>
                        </div>
                        {cat.description && (
                          <p className="mt-1 line-clamp-2 text-xs text-slate-500">{cat.description}</p>
                        )}
                        <p className="mt-2 text-xs font-medium text-brand-700">
                          {cat.items_count} {cat.items_count === 1 ? "item" : "items"}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2.5">
                      <button
                        type="button"
                        onClick={() => handleToggleCategoryActive(cat)}
                        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-semibold ${
                          cat.is_active
                            ? "border-slate-200 text-slate-700 hover:bg-slate-100"
                            : "border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                        }`}
                      >
                        <Power className="h-3.5 w-3.5" />
                        {cat.is_active ? "Deactivate" : "Activate"}
                      </button>

                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingCategory(cat);
                            setCategoryModalOpen(true);
                          }}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                          title="Edit Category"
                        >
                          <Pencil className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteCategory(cat)}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600"
                          title="Delete Category"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        ) : (
          <section className="space-y-4">
            <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm lg:flex-row lg:items-center lg:justify-between">
              <form onSubmit={handleSearch} className="flex flex-1 flex-wrap gap-2">
                <div className="relative min-w-[200px] flex-1">
                  <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    type="text"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search by food name..."
                    className="w-full rounded-lg border border-slate-300 py-1.5 pl-9 pr-3 text-sm"
                  />
                </div>

                <select
                  value={selectedCategory}
                  onChange={(e) => setSelectedCategory(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm text-slate-700"
                >
                  <option value="">All Categories</option>
                  {categories.map((cat) => (
                    <option key={cat.id} value={cat.id}>
                      {cat.name}
                    </option>
                  ))}
                </select>

                <select
                  value={foodTypeFilter}
                  onChange={(e) => setFoodTypeFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm text-slate-700"
                >
                  <option value="">All Food Types</option>
                  <option value="VEG">VEG</option>
                  <option value="NON_VEG">NON-VEG</option>
                </select>

                <button
                  type="submit"
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
                >
                  Search
                </button>
              </form>

              <button
                type="button"
                onClick={() => {
                  setEditingItem(null);
                  setItemModalOpen(true);
                }}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700"
              >
                <Plus className="h-4 w-4" />
                Add Food Item
              </button>
            </div>

            {activeCategoryCount === 0 && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                <span>
                  Create at least one active category before saving a food item.
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setEditingCategory(null);
                    setCategoryModalOpen(true);
                  }}
                  className="rounded-lg bg-amber-600 px-3 py-1 font-semibold text-white hover:bg-amber-700"
                >
                  + Add Category
                </button>
              </div>
            )}

            {items.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
                <Utensils className="mx-auto mb-2 h-8 w-8 text-slate-300" />
                <p className="text-sm font-semibold text-slate-700">No food items found</p>
                <p className="mt-1 text-xs text-slate-500">
                  {categories.length === 0
                    ? "Add a category first, then click Add Food Item to build your menu."
                    : "Click Add Food Item above or adjust your search and category filters."}
                </p>
              </div>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {items.map((item) => {
                  const isVeg = item.food_type ? item.food_type === "VEG" : item.is_veg;
                  return (
                    <div
                      key={item.id}
                      className={`flex flex-col justify-between overflow-hidden rounded-xl border bg-white shadow-sm ${
                        item.is_active ? "border-slate-200" : "border-slate-200 opacity-65"
                      }`}
                    >
                      <div>
                        <div className="relative h-40 bg-slate-100">
                          {item.image_url ? (
                            <img
                              src={item.image_url}
                              alt={item.name}
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <div className="flex h-full items-center justify-center text-slate-400">
                              <Utensils className="h-8 w-8" />
                            </div>
                          )}
                          <span
                            className={`absolute left-2.5 top-2.5 rounded-full px-2 py-0.5 text-[11px] font-bold ${
                              isVeg ? "bg-emerald-600 text-white" : "bg-red-600 text-white"
                            }`}
                          >
                            {isVeg ? "VEG" : "NON-VEG"}
                          </span>
                          {!item.is_active && (
                            <span className="absolute right-2.5 top-2.5 rounded-full bg-slate-800 px-2 py-0.5 text-[10px] font-bold text-white">
                              INACTIVE
                            </span>
                          )}
                        </div>

                        <div className="p-4">
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <p className="text-xs font-medium text-brand-600">{item.category_name}</p>
                              <h3 className="font-bold text-slate-900">{item.name}</h3>
                            </div>
                            <span className="text-sm font-bold text-slate-900">
                              {formatCurrency(item.price)}
                            </span>
                          </div>
                          {item.description && (
                            <p className="mt-1.5 line-clamp-2 text-xs text-slate-500">
                              {item.description}
                            </p>
                          )}
                          <p className="mt-2 flex items-center gap-1 text-xs text-slate-400">
                            <Clock className="h-3.5 w-3.5" /> Prep: {item.preparation_time ?? 15} mins • Order #{item.display_order ?? 0}
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2.5">
                        <button
                          type="button"
                          onClick={() => handleToggleAvailability(item)}
                          className={`rounded-full px-2.5 py-1 text-xs font-semibold transition ${
                            item.is_available
                              ? "bg-emerald-100 text-emerald-800 hover:bg-emerald-200"
                              : "bg-rose-100 text-rose-700 hover:bg-rose-200"
                          }`}
                        >
                          {item.is_available ? "Available" : "Unavailable"}
                        </button>

                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingItem(item);
                              setItemModalOpen(true);
                            }}
                            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                            title="Edit Food Item"
                          >
                            <Pencil className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteItem(item)}
                            className="rounded-lg p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600"
                            title="Delete Food Item"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        )}
      </main>

      <CategoryFormModal
        isOpen={categoryModalOpen}
        onClose={() => setCategoryModalOpen(false)}
        onSave={handleSaveCategory}
        initialCategory={editingCategory}
      />

      <MenuFormModal
        isOpen={itemModalOpen}
        onClose={() => setItemModalOpen(false)}
        onSave={handleSaveItem}
        categories={categories}
        initialItem={editingItem}
      />
    </div>
  );
}
