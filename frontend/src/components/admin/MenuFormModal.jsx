import { X } from "lucide-react";
import { useEffect, useState } from "react";

const ALLOWED_EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp"];

export default function MenuFormModal({ isOpen, onClose, onSave, categories, initialItem }) {
  const activeCategories = categories.filter((c) => c.is_active);
  const selectableCategories =
    initialItem && !activeCategories.some((c) => c.id === initialItem.category)
      ? [
          ...activeCategories,
          ...categories.filter((c) => c.id === initialItem.category),
        ]
      : activeCategories;

  const [form, setForm] = useState({
    category: "",
    name: "",
    description: "",
    price: "",
    food_type: "VEG",
    is_available: true,
    is_active: true,
    preparation_time: 15,
    display_order: 0,
  });
  const [imageFile, setImageFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (initialItem) {
      setForm({
        category: initialItem.category,
        name: initialItem.name,
        description: initialItem.description || "",
        price: initialItem.price,
        food_type: initialItem.food_type || (initialItem.is_veg === false ? "NON_VEG" : "VEG"),
        is_available: initialItem.is_available,
        is_active: initialItem.is_active ?? true,
        preparation_time: initialItem.preparation_time ?? 15,
        display_order: initialItem.display_order ?? 0,
      });
      setPreviewUrl(initialItem.image_url || null);
    } else {
      setForm({
        category: selectableCategories[0]?.id || "",
        name: "",
        description: "",
        price: "",
        food_type: "VEG",
        is_available: true,
        is_active: true,
        preparation_time: 15,
        display_order: 0,
      });
      setPreviewUrl(null);
    }
    setImageFile(null);
    setError("");
  }, [initialItem, categories, isOpen]);

  if (!isOpen) return null;

  const handleImageChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      setError("Only JPG, JPEG, PNG, and WEBP images are allowed.");
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      setError("Image size must be 2 MB or smaller.");
      return;
    }
    setError("");
    setImageFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!form.category) {
      setError("Please create and select an active category first.");
      return;
    }
    if (!form.name.trim()) {
      setError("Food Name is required.");
      return;
    }
    if (!form.price || Number(form.price) <= 0) {
      setError("Price in INR must be greater than zero.");
      return;
    }

    setSaving(true);
    setError("");

    const payload = new FormData();
    payload.append("category", form.category);
    payload.append("name", form.name.trim());
    payload.append("description", form.description.trim());
    payload.append("price", Number(form.price).toFixed(2));
    payload.append("food_type", form.food_type);
    payload.append("is_available", form.is_available);
    payload.append("is_active", form.is_active);
    payload.append("preparation_time", form.preparation_time || 15);
    payload.append("display_order", form.display_order || 0);
    if (imageFile) {
      payload.append("image", imageFile);
    }

    try {
      await onSave(payload, initialItem?.id);
      onClose();
    } catch (err) {
      const data = err.response?.data;
      setError(
        data?.name?.[0] ||
          data?.price?.[0] ||
          data?.image?.[0] ||
          data?.detail ||
          (typeof data === "string" ? data : JSON.stringify(data || "Failed to save food item."))
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold text-slate-900">
            {initialItem ? "Edit Food Item" : "Add Food Item"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && (
          <div className="mb-3 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Food Name <span className="text-red-500">*</span>
            </label>
            <input
              type="text"
              required
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="e.g. Paneer Butter Masala"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Category <span className="text-red-500">*</span>
            </label>
            <select
              required
              value={form.category}
              onChange={(e) => setForm({ ...form, category: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {selectableCategories.length === 0 ? (
                <option value="">No active categories found</option>
              ) : (
                selectableCategories.map((cat) => (
                  <option key={cat.id} value={cat.id}>
                    {cat.name}
                    {!cat.is_active ? " (Inactive)" : ""}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Description</label>
            <textarea
              rows={2}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              placeholder="Ingredients, spice level, or portion size"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Price in INR <span className="text-red-500">*</span>
              </label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                value={form.price}
                onChange={(e) => setForm({ ...form, price: e.target.value })}
                placeholder="250.00"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Preparation Time (mins)
              </label>
              <input
                type="number"
                min="1"
                value={form.preparation_time}
                onChange={(e) => setForm({ ...form, preparation_time: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="col-span-2 sm:col-span-1">
              <label className="mb-1 block text-xs font-semibold text-slate-700">Display Order</label>
              <input
                type="number"
                min="0"
                value={form.display_order}
                onChange={(e) => setForm({ ...form, display_order: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Food Type</label>
            <div className="grid grid-cols-2 gap-2">
              {[
                { value: "VEG", label: "VEG", activeClass: "border-emerald-600 bg-emerald-50 text-emerald-800" },
                { value: "NON_VEG", label: "NON-VEG", activeClass: "border-red-600 bg-red-50 text-red-800" },
              ].map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setForm({ ...form, food_type: opt.value })}
                  className={`rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                    form.food_type === opt.value
                      ? opt.activeClass
                      : "border-slate-200 text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <button
              type="button"
              onClick={() => setForm({ ...form, is_available: !form.is_available })}
              className={`flex items-center justify-between rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                form.is_available
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-rose-200 bg-rose-50 text-rose-700"
              }`}
            >
              <span>Availability</span>
              <span>{form.is_available ? "Available" : "Unavailable"}</span>
            </button>

            <button
              type="button"
              onClick={() => setForm({ ...form, is_active: !form.is_active })}
              className={`flex items-center justify-between rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                form.is_active
                  ? "border-brand-200 bg-brand-50 text-brand-800"
                  : "border-slate-200 bg-slate-100 text-slate-600"
              }`}
            >
              <span>Menu Visibility</span>
              <span>{form.is_active ? "Active" : "Inactive"}</span>
            </button>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Food Image Upload (JPG, PNG, WEBP • max 2 MB)
            </label>
            <input
              type="file"
              accept=".jpg,.jpeg,.png,.webp"
              onChange={handleImageChange}
              className="w-full text-xs text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-brand-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-brand-700 hover:file:bg-brand-100"
            />
            {previewUrl && (
              <img
                src={previewUrl}
                alt="Food Preview"
                className="mt-2 h-28 w-44 rounded-lg border border-slate-200 object-cover"
              />
            )}
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Food Item"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
