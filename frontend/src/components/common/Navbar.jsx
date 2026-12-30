import { LogOut, UtensilsCrossed } from "lucide-react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import StatusBadge from "./StatusBadge";

const ADMIN_LINKS = [
  { to: "/admin", label: "Staff", end: true },
  { to: "/admin/tables", label: "Tables & QR" },
  { to: "/admin/menu", label: "Menu" },
  { to: "/admin/orders", label: "Orders" },
  { to: "/admin/service", label: "Waiter & Service" },
  { to: "/admin/discounts", label: "Discounts" },
  { to: "/admin/billing", label: "Billing & Payments" },
];

const WAITER_LINKS = [
  { to: "/waiter", label: "Waiter Dashboard", end: true },
];

const KITCHEN_LINKS = [
  { to: "/kitchen", label: "KDS Queue", end: true },
  { to: "/kitchen/menu", label: "Item Availability" },
];

export default function Navbar({ title }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/staff/login");
  };

  const navLinks =
    user?.role === "ADMIN"
      ? ADMIN_LINKS
      : user?.role === "WAITER"
      ? WAITER_LINKS
      : user?.role === "KITCHEN"
      ? KITCHEN_LINKS
      : [];

  return (
    <header className="no-print sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-600 text-white">
              <UtensilsCrossed className="h-5 w-5" />
            </div>
            <h1 className="text-base font-bold text-slate-900 sm:text-lg">
              SmartDine {title ? `• ${title}` : ""}
            </h1>
          </div>

          {navLinks.length > 0 && (
            <nav className="hidden items-center gap-1 md:flex">
              {navLinks.map((link) => (
                <NavLink
                  key={link.to}
                  to={link.to}
                  end={link.end}
                  className={({ isActive }) =>
                    `rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                      isActive
                        ? "bg-brand-50 text-brand-700"
                        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    }`
                  }
                >
                  {link.label}
                </NavLink>
              ))}
            </nav>
          )}
        </div>

        {user && (
          <div className="flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-semibold text-slate-800">{user.full_name}</p>
              <p className="text-xs text-slate-500">@{user.username}</p>
            </div>
            <StatusBadge value={user.role} />
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
            >
              <LogOut className="h-4 w-4" />
              <span className="hidden sm:inline">Logout</span>
            </button>
          </div>
        )}
      </div>

      {navLinks.length > 0 && (
        <nav className="flex gap-1 overflow-x-auto border-t border-slate-100 px-4 py-2 md:hidden">
          {navLinks.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end={link.end}
              className={({ isActive }) =>
                `whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  isActive
                    ? "bg-brand-50 text-brand-700"
                    : "text-slate-600 hover:bg-slate-100"
                }`
              }
            >
              {link.label}
            </NavLink>
          ))}
        </nav>
      )}
    </header>
  );
}
