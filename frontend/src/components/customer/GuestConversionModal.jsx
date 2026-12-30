import { CheckCircle2, Gift, Phone, Sparkles, UserCheck, X } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchGuestConversionOffer } from "../../api/loyaltyApi";
import { formatCurrency } from "../../utils/formatCurrency";

const BENEFITS = [
  "Exclusive next-order discounts.",
  "Special personalized coupon offers.",
  "Reward points on eligible orders.",
  "Access to your order history.",
  "Exclusive customer benefits.",
];

function formatEligibilityLabel(offer) {
  if (!offer) return "";
  if (offer.rule_type === "FIRST_ORDER") return "Eligible on your 1st verified order";
  if (offer.rule_type === "SECOND_ORDER") return "Eligible on your 2nd order (1 completed order)";
  const min = offer.min_completed_orders ?? 0;
  const max = offer.max_completed_orders;
  if (max !== null && max !== undefined) {
    return `Eligible for ${min}–${max} completed orders`;
  }
  return min > 0 ? `Eligible after ${min}+ completed orders` : "Available to registered members";
}

export default function GuestConversionModal({
  isOpen,
  qrToken,
  onClose,
  onLoginWithOtp,
  onContinueAsGuest,
}) {
  const [promo, setPromo] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!isOpen || !qrToken) return;
    let cancelled = false;
    setLoading(true);
    fetchGuestConversionOffer(qrToken)
      .then((data) => {
        if (!cancelled) setPromo(data);
      })
      .catch(() => {
        if (!cancelled) setPromo(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, qrToken]);

  if (!isOpen) return null;

  const title = promo?.promotional_title || "🎉 Unlock Exclusive Benefits!";
  const message =
    promo?.promotional_message ||
    "Order as a registered customer and enjoy special discounts on your next order!";
  const activeOffer = promo?.has_active_offer ? promo.offer : null;

  return (
    <div className="fixed inset-0 z-[65] flex items-center justify-center bg-slate-900/60 p-4">
      <div className="w-full max-w-md overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="bg-gradient-to-r from-brand-600 to-indigo-600 px-5 py-4 text-white">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/15">
                <Gift className="h-5 w-5 text-white" />
              </div>
              <div>
                <h3 className="text-base font-extrabold leading-tight">{title}</h3>
                <p className="mt-0.5 text-xs text-white/90">SmartDine Member Privileges</p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1 text-white/80 hover:bg-white/15 hover:text-white"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <div className="space-y-4 p-5">
          <p className="text-sm font-medium leading-relaxed text-slate-700">{message}</p>

          {loading ? (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-500">
              Checking active member offers...
            </div>
          ) : activeOffer ? (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 p-3.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1 font-bold text-emerald-900">
                  <Sparkles className="h-3.5 w-3.5 text-emerald-600" />
                  {activeOffer.name}
                </span>
                <span className="rounded-full bg-emerald-600 px-2.5 py-0.5 text-[11px] font-bold text-white">
                  {activeOffer.discount_type === "PERCENTAGE"
                    ? `${activeOffer.discount_value}% OFF`
                    : `${formatCurrency(activeOffer.discount_value)} OFF`}
                </span>
              </div>
              {activeOffer.description && (
                <p className="mt-1 text-slate-600">{activeOffer.description}</p>
              )}
              <div className="mt-2 space-y-0.5 text-[11px] text-emerald-900/90">
                <p>
                  • Min order: <strong>{formatCurrency(activeOffer.min_order_amount)}</strong>
                  {activeOffer.max_discount_amount
                    ? ` • Max cap: ${formatCurrency(activeOffer.max_discount_amount)}`
                    : ""}
                </p>
                <p>• Condition: {formatEligibilityLabel(activeOffer)}</p>
                {activeOffer.valid_until && (
                  <p>
                    • Valid until{" "}
                    {new Date(activeOffer.valid_until).toLocaleDateString("en-IN", {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    })}
                  </p>
                )}
              </div>
              <p className="mt-2 text-[10px] font-medium text-emerald-700">
                Offer applies at checkout when order &amp; eligibility conditions are met.
              </p>
            </div>
          ) : (
            <div className="rounded-xl border border-indigo-100 bg-indigo-50/70 p-3 text-xs text-indigo-900">
              <p className="font-semibold">Exclusive Member Offers &amp; Perks</p>
              <p className="mt-0.5 text-[11px] text-indigo-800/80">
                Register with Mobile OTP to unlock seasonal offers, personalized coupons, and reward points whenever new promotions are active.
              </p>
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
            <p className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-600">
              Benefits
            </p>
            <ul className="space-y-1.5 text-xs text-slate-700">
              {BENEFITS.map((item) => (
                <li key={item} className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="flex flex-col gap-2 pt-1 sm:flex-row">
            <button
              type="button"
              onClick={onLoginWithOtp}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-brand-700 sm:w-1/2"
            >
              <Phone className="h-3.5 w-3.5" />
              Login with Mobile OTP
            </button>
            <button
              type="button"
              onClick={onContinueAsGuest}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50 sm:w-1/2"
            >
              <UserCheck className="h-3.5 w-3.5" />
              Continue as Guest
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
