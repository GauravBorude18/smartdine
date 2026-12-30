import {
  CheckCircle2,
  ClipboardList,
  Gift,
  Phone,
  QrCode,
  ShoppingBag,
  UserCheck,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchPublicMenu } from "../../api/publicApi";
import Loader from "../../components/common/Loader";
import CartDrawer from "../../components/customer/CartDrawer";
import CategoryTabs from "../../components/customer/CategoryTabs";
import CustomerRewardsCard from "../../components/customer/CustomerRewardsCard";
import GuestConversionModal from "../../components/customer/GuestConversionModal";
import MenuCard from "../../components/customer/MenuCard";
import OtpVerificationModal from "../../components/customer/OtpVerificationModal";
import { useCart } from "../../context/CartContext";
import { formatCurrency } from "../../utils/formatCurrency";

export default function CustomerMenuPage() {
  const { qrToken } = useParams();
  const {
    tableInfo,
    tableError,
    resolvingTable,
    loyaltyCustomer,
    isGuestMode,
    enableGuestMode,
    setVerifiedLoyaltySession,
    initTableSession,
    cartItems,
    addItem,
    updateQuantity,
    subtotal,
    totalCount,
  } = useCart();

  const [categories, setCategories] = useState([]);
  const [items, setItems] = useState([]);
  const [loadingMenu, setLoadingMenu] = useState(true);
  const [selectedCategory, setSelectedCategory] = useState("");
  const [search, setSearch] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);
  const [showGuestConversion, setShowGuestConversion] = useState(false);
  const [showOtpModal, setShowOtpModal] = useState(false);
  const [confirmedOrder, setConfirmedOrder] = useState(null);

  useEffect(() => {
    if (qrToken) {
      initTableSession(qrToken);
    }
  }, [qrToken]);

  const loadMenu = async () => {
    setLoadingMenu(true);
    try {
      const data = await fetchPublicMenu({
        ...(selectedCategory ? { category: selectedCategory } : {}),
        ...(search.trim() ? { search: search.trim() } : {}),
        ...(vegOnly ? { food_type: "VEG" } : {}),
      });
      setCategories(data.categories);
      setItems(data.items);
    } finally {
      setLoadingMenu(false);
    }
  };

  useEffect(() => {
    loadMenu();
  }, [selectedCategory, vegOnly]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadMenu();
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);

  if (!qrToken) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 text-center shadow-sm">
          <QrCode className="mx-auto mb-3 h-10 w-10 text-brand-600" />
          <h1 className="text-xl font-bold text-slate-900">SmartDine Digital Menu</h1>
          <p className="mt-2 text-sm text-slate-600">
            Scan the QR code placed on your restaurant table to browse the digital menu.
          </p>
          <Link
            to="/staff/login"
            className="mt-5 inline-block rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Staff Login
          </Link>
        </div>
      </div>
    );
  }

  if (resolvingTable) {
    return <Loader label="Identifying your table..." />;
  }

  if (tableError) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-red-200 bg-white p-6 text-center shadow-sm">
          <QrCode className="mx-auto mb-3 h-10 w-10 text-red-500" />
          <h1 className="text-lg font-bold text-slate-900">Table QR Not Valid</h1>
          <p className="mt-2 text-sm text-red-600">{tableError}</p>
        </div>
      </div>
    );
  }

  const qtyMap = new Map(cartItems.map((ci) => [ci.menu_item_id, ci.quantity]));

  return (
    <div className="min-h-screen bg-slate-50 pb-24">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-2 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-600 text-white">
              <UtensilsCrossed className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold text-slate-900">SmartDine</h1>
              {tableInfo && (
                <p className="text-xs font-semibold text-brand-700">
                  Table {tableInfo.table_number} • {tableInfo.capacity} Seats
                  {loyaltyCustomer ? ` • ${loyaltyCustomer.full_name}` : ""}
                </p>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Link
              to={`/m/${qrToken}/orders`}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <ClipboardList className="h-4 w-4 text-brand-600" />
              My Orders
            </Link>
            <button
              type="button"
              onClick={() => setCartOpen(true)}
              className="relative inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-3 py-2 text-xs font-semibold text-white hover:bg-brand-700"
            >
              <ShoppingBag className="h-4 w-4" />
              Cart ({totalCount})
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-5 px-4 py-5">
        {!loyaltyCustomer && !isGuestMode && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-indigo-200 bg-gradient-to-r from-indigo-50 via-white to-brand-50 p-4 shadow-sm">
            <div className="flex items-start gap-2.5">
              <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-brand-100 text-brand-700">
                <Gift className="h-4 w-4" />
              </div>
              <div>
                <p className="text-sm font-bold text-slate-900">
                  Welcome to SmartDine! Choose how you would like to order
                </p>
                <p className="text-xs text-slate-600">
                  Register with Mobile OTP for offers, reward points &amp; history, or continue smoothly as a Guest.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowOtpModal(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-brand-700"
              >
                <Phone className="h-3.5 w-3.5" />
                Login with Mobile OTP
              </button>
              <button
                type="button"
                onClick={() => setShowGuestConversion(true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50"
              >
                <UserCheck className="h-3.5 w-3.5" />
                Continue as Guest
              </button>
            </div>
          </div>
        )}

        {!loyaltyCustomer && isGuestMode && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs shadow-sm">
            <span className="font-medium text-slate-600">
              Ordering as <strong className="text-slate-900">Guest</strong> (no OTP required).
            </span>
            <button
              type="button"
              onClick={() => setShowOtpModal(true)}
              className="font-bold text-brand-600 hover:underline"
            >
              Login with Mobile OTP for Discounts &amp; Points
            </button>
          </div>
        )}

        <CustomerRewardsCard
          qrToken={qrToken}
          loyaltyCustomer={loyaltyCustomer}
          refreshKey={confirmedOrder?.id || 0}
        />

        <CategoryTabs
          categories={categories}
          selectedCategory={selectedCategory}
          onSelectCategory={setSelectedCategory}
          search={search}
          onSearchChange={setSearch}
          vegOnly={vegOnly}
          onToggleVegOnly={() => setVegOnly((v) => !v)}
        />

        {loadingMenu ? (
          <Loader label="Loading digital menu..." />
        ) : items.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
            <UtensilsCrossed className="mx-auto mb-2 h-8 w-8 text-slate-300" />
            <p className="text-sm font-semibold text-slate-700">No food items available right now</p>
            <p className="mt-1 text-xs text-slate-500">
              Try clearing your search or category filters, or check back shortly.
            </p>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((item) => (
              <MenuCard
                key={item.id}
                item={item}
                quantity={qtyMap.get(item.id) || 0}
                onAdd={addItem}
                onUpdateQuantity={updateQuantity}
                showOrderControls={true}
              />
            ))}
          </div>
        )}
      </main>

      {totalCount > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200 bg-white/95 px-4 py-3 shadow-lg backdrop-blur">
          <div className="mx-auto flex max-w-5xl items-center justify-between">
            <div>
              <p className="text-xs font-semibold text-slate-500">
                {totalCount} {totalCount === 1 ? "item" : "items"} in cart
              </p>
              <p className="text-base font-bold text-slate-900">{formatCurrency(subtotal)}</p>
            </div>
            <button
              type="button"
              onClick={() => setCartOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-brand-700"
            >
              <ShoppingBag className="h-4 w-4" />
              View Cart &amp; Order
            </button>
          </div>
        </div>
      )}

      <CartDrawer
        isOpen={cartOpen}
        onClose={() => setCartOpen(false)}
        onOrderPlaced={(order) => setConfirmedOrder(order)}
      />

      <GuestConversionModal
        isOpen={showGuestConversion}
        qrToken={qrToken}
        onClose={() => setShowGuestConversion(false)}
        onLoginWithOtp={() => {
          setShowGuestConversion(false);
          setShowOtpModal(true);
        }}
        onContinueAsGuest={() => {
          enableGuestMode();
          setShowGuestConversion(false);
        }}
      />

      <OtpVerificationModal
        isOpen={showOtpModal}
        qrToken={qrToken}
        onClose={() => setShowOtpModal(false)}
        onVerified={(payload) => {
          setVerifiedLoyaltySession(payload);
          setShowOtpModal(false);
        }}
      />

      {confirmedOrder && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2.5 text-emerald-700">
                <CheckCircle2 className="h-7 w-7" />
                <div>
                  <h3 className="text-base font-bold text-slate-900">Order Confirmed!</h3>
                  <p className="text-xs text-slate-500">Sent to kitchen • Table {confirmedOrder.table_number}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setConfirmedOrder(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 rounded-xl bg-slate-50 p-4 text-sm">
              <div className="flex items-center justify-between border-b border-slate-200 pb-2">
                <span className="text-xs text-slate-500">Order Number</span>
                <strong className="font-mono text-slate-900">{confirmedOrder.order_number}</strong>
              </div>
              <div className="mt-2 flex items-center justify-between text-xs text-slate-600">
                <span>Customer</span>
                <strong className="text-slate-800">{confirmedOrder.customer_name}</strong>
              </div>
              <ul className="mt-3 divide-y divide-slate-200 border-t border-slate-200 pt-2">
                {confirmedOrder.items.map((oi) => (
                  <li key={oi.id} className="flex justify-between py-1.5 text-xs">
                    <span>
                      <strong>{oi.quantity}x</strong> {oi.item_name_snapshot}
                    </span>
                    <span className="font-semibold">{formatCurrency(oi.line_total)}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-2 space-y-1 border-t border-slate-200 pt-2 text-xs">
                <div className="flex justify-between text-slate-600">
                  <span>Subtotal</span>
                  <span>{formatCurrency(confirmedOrder.subtotal)}</span>
                </div>
                {Number(confirmedOrder.discount_amount) > 0 && (
                  <div className="flex justify-between font-semibold text-emerald-700">
                    <span>
                      Savings
                      {confirmedOrder.applied_discount_name
                        ? ` (${confirmedOrder.applied_discount_name})`
                        : ""}
                    </span>
                    <span>-{formatCurrency(confirmedOrder.discount_amount)}</span>
                  </div>
                )}
                {Number(confirmedOrder.points_discount_amount) > 0 && (
                  <div className="flex justify-between font-semibold text-amber-700">
                    <span>Reward Points ({confirmedOrder.points_redeemed} pts)</span>
                    <span>-{formatCurrency(confirmedOrder.points_discount_amount)}</span>
                  </div>
                )}
                <div className="flex justify-between pt-1 text-sm font-bold text-slate-900">
                  <span>Total</span>
                  <span>{formatCurrency(confirmedOrder.net_amount)}</span>
                </div>
              </div>
            </div>

            <p className="mt-3 text-xs text-slate-500">
              Your order is currently <strong>PENDING</strong>. You can edit or cancel it in My
              Orders until the kitchen accepts it.
            </p>

            <div className="mt-5 flex gap-2">
              <button
                type="button"
                onClick={() => setConfirmedOrder(null)}
                className="w-1/2 rounded-xl border border-slate-300 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50"
              >
                Continue Ordering
              </button>
              <Link
                to={`/m/${qrToken}/orders`}
                className="flex w-1/2 items-center justify-center rounded-xl bg-brand-600 py-2.5 text-xs font-bold text-white hover:bg-brand-700"
              >
                View My Orders
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
