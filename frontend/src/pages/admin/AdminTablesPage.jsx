import { PlusCircle, QrCode } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchStaffList } from "../../api/authApi";
import {
  createTable,
  deleteTable,
  downloadTableQRBlob,
  fetchTables,
  regenerateTableQR,
  updateTable,
} from "../../api/tableApi";
import TableQRCard from "../../components/admin/TableQRCard";
import Loader from "../../components/common/Loader";
import Navbar from "../../components/common/Navbar";

export default function AdminTablesPage() {
  const [tables, setTables] = useState([]);
  const [waiters, setWaiters] = useState([]);
  const [loading, setLoading] = useState(true);
  const [tableNumber, setTableNumber] = useState("");
  const [capacity, setCapacity] = useState(4);
  const [assignedWaiter, setAssignedWaiter] = useState("");
  const [filterMode, setFilterMode] = useState("ALL");
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);

  const loadTables = async () => {
    try {
      const [data, staff] = await Promise.all([
        fetchTables(),
        fetchStaffList().catch(() => []),
      ]);
      setTables(data);
      setWaiters(
        Array.isArray(staff)
          ? staff.filter((u) => u.role === "WAITER" && u.is_active)
          : []
      );
    } catch (_err) {
      setError("Unable to load tables.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTables();
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreating(true);
    setError("");
    try {
      await createTable({
        table_number: tableNumber.trim(),
        capacity: Number(capacity),
        ...(assignedWaiter ? { assigned_waiter: Number(assignedWaiter) } : {}),
      });
      setTableNumber("");
      setCapacity(4);
      setAssignedWaiter("");
      await loadTables();
    } catch (err) {
      const details = err.response?.data;
      setError(typeof details === "string" ? details : JSON.stringify(details));
    } finally {
      setCreating(false);
    }
  };

  const handleWaiterChange = async (id, waiterId) => {
    setError("");
    try {
      await updateTable(id, { assigned_waiter: waiterId ? Number(waiterId) : null });
      await loadTables();
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to assign waiter.");
    }
  };

  const handleStatusChange = async (id, statusValue) => {
    setError("");
    await updateTable(id, {
      status: statusValue,
      is_active: statusValue !== "INACTIVE",
    });
    await loadTables();
  };

  const handleToggleActive = async (table) => {
    setError("");
    await updateTable(table.id, { is_active: !table.is_active });
    await loadTables();
  };

  const handleRegenerateQR = async (id) => {
    setError("");
    await regenerateTableQR(id);
    await loadTables();
  };

  const handleDownloadQR = async (table) => {
    const blob = await downloadTableQRBlob(table.id);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `SmartDine_Table_${table.table_number}_QR.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const handlePrintQR = (table) => {
    if (!table.qr_code_image_url) return;
    const printWin = window.open("", "_blank", "width=420,height=520");
    if (!printWin) return;
    printWin.document.write(`
      <!doctype html>
      <html>
        <head>
          <title>SmartDine Table ${table.table_number} QR</title>
          <style>
            body { font-family: system-ui, sans-serif; text-align: center; padding: 32px; color: #0f172a; }
            img { width: 260px; height: 260px; object-fit: contain; border: 1px solid #e2e8f0; border-radius: 12px; padding: 12px; }
            h1 { margin: 0 0 6px; font-size: 22px; }
            p { margin: 6px 0; font-size: 13px; color: #475569; }
          </style>
        </head>
        <body>
          <h1>SmartDine • Table ${table.table_number}</h1>
          <p>Scan to view menu &amp; order</p>
          <img src="${table.qr_code_image_url}" alt="QR Code" onload="window.print()" />
          <p>${table.qr_url}</p>
        </body>
      </html>
    `);
    printWin.document.close();
  };

  const handleDelete = async (table) => {
    setError("");
    if (!window.confirm(`Delete Table ${table.table_number}?`)) return;
    try {
      await deleteTable(table.id);
      await loadTables();
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to delete table.");
    }
  };

  const visibleTables = tables.filter((t) => {
    if (filterMode === "ACTIVE") return t.is_active;
    if (filterMode === "INACTIVE") return !t.is_active;
    return true;
  });

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar title="Tables & QR Codes" />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3 flex items-center gap-2">
            <QrCode className="h-5 w-5 text-brand-600" />
            <h2 className="text-base font-semibold text-slate-900">Add Restaurant Table</h2>
          </div>

          {error && (
            <div className="mb-3 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">
              {error}
            </div>
          )}

          <form onSubmit={handleCreate} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <label className="mb-1 block text-xs font-medium text-slate-600">Table Number / Label</label>
              <input
                type="text"
                required
                value={tableNumber}
                onChange={(e) => setTableNumber(e.target.value)}
                placeholder="e.g. T-01 or Patio-2"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="w-full sm:w-40">
              <label className="mb-1 block text-xs font-medium text-slate-600">Capacity (Seats)</label>
              <input
                type="number"
                min="1"
                max="50"
                required
                value={capacity}
                onChange={(e) => setCapacity(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="w-full sm:w-52">
              <label className="mb-1 block text-xs font-medium text-slate-600">Assign Waiter (Optional)</label>
              <select
                value={assignedWaiter}
                onChange={(e) => setAssignedWaiter(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Unassigned</option>
                {waiters.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.full_name} (@{w.username})
                  </option>
                ))}
              </select>
            </div>
            <button
              type="submit"
              disabled={creating}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
            >
              <PlusCircle className="h-4 w-4" />
              {creating ? "Generating QR..." : "Create Table"}
            </button>
          </form>
        </section>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-bold text-slate-900">
            Restaurant Tables ({visibleTables.length})
          </h2>
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
            {["ALL", "ACTIVE", "INACTIVE"].map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setFilterMode(mode)}
                className={`rounded-md px-3 py-1 text-xs font-semibold transition ${
                  filterMode === mode
                    ? "bg-brand-600 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <Loader label="Loading tables and QR codes..." />
        ) : visibleTables.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
            No tables match this filter. Add a table above to auto-generate its unique QR code.
          </div>
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {visibleTables.map((table) => (
              <TableQRCard
                key={table.id}
                table={table}
                waiters={waiters}
                onStatusChange={handleStatusChange}
                onWaiterChange={handleWaiterChange}
                onToggleActive={handleToggleActive}
                onRegenerateQR={handleRegenerateQR}
                onDownloadQR={handleDownloadQR}
                onPrintQR={handlePrintQR}
                onDelete={handleDelete}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
