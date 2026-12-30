import {
  Award,
  BadgePercent,
  CheckCircle2,
  Coins,
  Edit3,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Tag,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { previewOrderDiscount, updateCustomerProfile } from "../../api/loyaltyApi";
import { createPublicOrder } from "../../api/publicApi";
import { useCart } from "../../context/CartContext";
import { formatCurrency } from "../../utils/formatCurrency";
import GuestConversionModal from "./GuestConversionModal";
import OtpVerificationModal from "./OtpVerificationModal";

function extractOrderError(err) {
  const data = err?.response?.data;
  if (!data) return "Failed to process request. Please try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  if (data.discount) return [].concat(data.discount)[0];
  if (data.redeem_points) return [].concat(data.redeem_points)[0];
  if (data.items) return [].concat(data.items)[0];
  if (data.qr_token) return [].concat(data.qr_token)[0];
  return JSON.stringify(data);
}

export default function CartDrawer({ isOpen, onClose, onOrderPlaced }) {
  const {
    qrToken,
    tableInfo,
    cartItems,
    checkoutRequestId,
    loyaltyCustomer,
    isGuestMode,
    enableGuestMode,
    setLoyaltyCustomer,
    setVerifiedLoyaltySession,
    clearLoyaltySession,
    updateQuantity,
    updateInstructions,
    removeItem,
    clearCart,
    subtotal,
  } = useCart();

  const [notes, setNotes] = useState("");
  const [guestName, setGuestName] = useState("");
  const [showOtpModal, setShowOtpModal] = useState(false);
  const [showGuestConversion, setShowGuestConversion] = useState(false);
  const [showSummaryStep, setShowSummaryStep] = useState(false);
  const [editingName, setEditingName] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [savingName, setSavingName] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  // Phase 6 loyalty & single-best discount preview state
  const [preview, setPreview] = useState(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [selectedDiscountId, setSelectedDiscountId] = useState(null);
  const [appliedPromoCode, setAppliedPromoCode] = useState("");
  const [promoInput, setPromoInput] = useState("");
  const [promoError, setPromoError] = useState("");
  const [skipDiscount, setSkipDiscount] = useState(false);
  const [userSelectedOffer, setUserSelectedOffer] = useState(false);
  const [redeemPointsInput, setRedeemPointsInput] = useState("");
  const [appliedRedeemPoints, setAppliedRedeemPoints] = useState(0);
  const [pointsError, setPointsError] = useState("");
  const [paymentMode, setPaymentMode] = useState("AFTER_MEAL");

  const cartSignature = cartItems
    .map((item) => `${item.menu_item_id}:${item.quantity}`)
    .join(",");

  useEffect(() => {
    setPreview(null);
    setSelectedDiscountId(null);
    setAppliedPromoCode("");
    setPromoInput("");
    setPromoError("");
    setSkipDiscount(false);
    setUserSelectedOffer(false);
    setRedeemPointsInput("");
    setAppliedRedeemPoints(0);
    setPointsError("");
    setShowSummaryStep(false);
  }, [qrToken]);

  useEffect(() => {
    setPreview(null);
    setSelectedDiscountId(null);
    setAppliedPromoCode("");
    setPromoInput("");
    setPromoError("");
    setSkipDiscount(false);
    setUserSelectedOffer(false);
    setRedeemPointsInput("");
    setAppliedRedeemPoints(0);
    setPointsError("");
    if (!loyaltyCustomer?.id) {
      setShowSummaryStep(false);
    }
  }, [loyaltyCustomer?.id]);

  const runPreview = async ({
    discountId = userSelectedOffer ? selectedDiscountId : null,
    promoCode = appliedPromoCode,
    skip = skipDiscount,
    redeemPoints = appliedRedeemPoints,
    allowFallback = true,
  } = {}) => {
    if (!loyaltyCustomer || cartItems.length === 0) return;
    setLoadingPreview(true);
    setPromoError("");
    setPointsError("");
    try {
      const data = await previewOrderDiscount({
        qr_token: qrToken,
        ...(discountId ? { discount_id: discountId } : {}),
        ...(promoCode ? { promo_code: promoCode } : {}),
        skip_discount: skip,
        redeem_points: redeemPoints || 0,
        items: cartItems.map((item) => ({
          menu_item_id: item.menu_item_id,
          quantity: item.quantity,
          special_instructions: item.special_instructions || "",
        })),
      });
      setPreview(data);
      setAppliedRedeemPoints(data.points_redeemed || 0);
      if (data.applied_discount) {
        setSelectedDiscountId(data.applied_discount.id);
      } else {
        setSelectedDiscountId(null);
      }
    } catch (err) {
      if (allowFallback && discountId && !promoCode) {
        setSelectedDiscountId(null);
        setUserSelectedOffer(false);
        await runPreview({
          discountId: null,
          promoCode: "",
          skip,
          redeemPoints,
          allowFallback: false,
        });
        return;
      }
      const msg = extractOrderError(err);
      if (err?.response?.data?.redeem_points) {
        setPointsError(msg);
        setAppliedRedeemPoints(0);
      } else {
        setPromoError(msg);
        if (promoCode) {
          setAppliedPromoCode("");
        }
      }
    } finally {
      setLoadingPreview(false);
    }
  };

  useEffect(() => {
    if (isOpen && showSummaryStep && loyaltyCustomer && cartItems.length > 0) {
      runPreview({
        discountId: userSelectedOffer ? selectedDiscountId : null,
        promoCode: appliedPromoCode,
        skip: skipDiscount,
        redeemPoints: appliedRedeemPoints,
      });
    }
  }, [isOpen, showSummaryStep, qrToken, loyaltyCustomer?.id, cartSignature, subtotal]);

  if (!isOpen) return null;

  const handleClose = () => {
    setShowSummaryStep(false);
    setError("");
    setPromoError("");
    onClose();
  };

  const handleProceedToReview = () => {
    if (cartItems.length === 0) return;
    setError("");
    setPromoError("");
    if (!loyaltyCustomer && !isGuestMode) {
      setShowGuestConversion(true);
      return;
    }
    setShowSummaryStep(true);
  };

  const handleOtpSuccess = (payload) => {
    setVerifiedLoyaltySession(payload);
    setSelectedDiscountId(null);
    setAppliedPromoCode("");
    setSkipDiscount(false);
    setUserSelectedOffer(false);
    setRedeemPointsInput("");
    setAppliedRedeemPoints(0);
    setPointsError("");
    setShowOtpModal(false);
    setShowSummaryStep(true);
  };

  const allowStacking = Boolean(
    (preview?.reward_summary || loyaltyCustomer?.reward_summary)?.config?.allow_stacking_with_coupons
  );

  const handleApplyPromo = async (e) => {
    e.preventDefault();
    const cleaned = promoInput.trim().toUpperCase();
    if (!cleaned) {
      setPromoError("Enter a promo code to apply.");
      return;
    }
    const nextRedeem = allowStacking ? appliedRedeemPoints : 0;
    if (!allowStacking) {
      setAppliedRedeemPoints(0);
      setRedeemPointsInput("");
    }
    setSelectedDiscountId(null);
    setUserSelectedOffer(false);
    setAppliedPromoCode(cleaned);
    setSkipDiscount(false);
    await runPreview({ discountId: null, promoCode: cleaned, skip: false, redeemPoints: nextRedeem });
  };

  const handleSelectOffer = async (offerId) => {
    setPromoInput("");
    setAppliedPromoCode("");
    setPromoError("");
    if (offerId === "NONE") {
      setSelectedDiscountId(null);
      setUserSelectedOffer(false);
      setSkipDiscount(true);
      await runPreview({
        discountId: null,
        promoCode: "",
        skip: true,
        redeemPoints: appliedRedeemPoints,
      });
      return;
    }
    const nextRedeem = allowStacking ? appliedRedeemPoints : 0;
    if (!allowStacking) {
      setAppliedRedeemPoints(0);
      setRedeemPointsInput("");
    }
    setSkipDiscount(false);
    setUserSelectedOffer(true);
    setSelectedDiscountId(offerId);
    await runPreview({
      discountId: offerId,
      promoCode: "",
      skip: false,
      redeemPoints: nextRedeem,
    });
  };

  const handleApplyRewardPoints = async (pointsCount) => {
    const parsed = Math.max(0, Math.floor(Number(pointsCount) || 0));
    if (parsed === 0) {
      setAppliedRedeemPoints(0);
      setRedeemPointsInput("");
      setPointsError("");
      await runPreview({ redeemPoints: 0 });
      return;
    }
    const nextSkip = allowStacking ? skipDiscount : true;
    const nextDiscountId = allowStacking ? (userSelectedOffer ? selectedDiscountId : null) : null;
    const nextPromo = allowStacking ? appliedPromoCode : "";
    if (!allowStacking) {
      setSkipDiscount(true);
      setSelectedDiscountId(null);
      setAppliedPromoCode("");
      setUserSelectedOffer(false);
    }
    setAppliedRedeemPoints(parsed);
    setRedeemPointsInput(String(parsed));
    await runPreview({
      discountId: nextDiscountId,
      promoCode: nextPromo,
      skip: nextSkip,
      redeemPoints: parsed,
    });
  };

  const handleSaveNameEdit = async () => {
    if (nameDraft.trim().length < 2) {
      setError("Full name must be at least 2 characters.");
      return;
    }
    setSavingName(true);
    setError("");
    try {
      const updated = await updateCustomerProfile({ full_name: nameDraft.trim() });
      setLoyaltyCustomer(updated);
      setEditingName(false);
    } catch (err) {
      setError(extractOrderError(err));
    } finally {
      setSavingName(false);
    }
  };

  const handlePlaceOrder = async () => {
    if (cartItems.length === 0 || submitting) return;
    if (!loyaltyCustomer && !isGuestMode) {
      setShowGuestConversion(true);
      return;
    }

    setSubmitting(true);
    setError("");
    try {
      const payload = loyaltyCustomer
        ? {
            qr_token: qrToken,
            notes: notes.trim(),
            client_request_id: checkoutRequestId,
            payment_mode: paymentMode,
            skip_discount: skipDiscount,
            redeem_points: appliedRedeemPoints || 0,
            ...(!skipDiscount && appliedPromoCode
              ? { promo_code: appliedPromoCode }
              : !skipDiscount && selectedDiscountId
              ? { discount_id: selectedDiscountId }
              : {}),
            items: cartItems.map((item) => ({
              menu_item_id: item.menu_item_id,
              quantity: item.quantity,
              special_instructions: item.special_instructions || "",
            })),
          }
        : {
            qr_token: qrToken,
            continue_as_guest: true,
            customer_name: guestName.trim() || "Guest",
            notes: notes.trim(),
            client_request_id: checkoutRequestId,
            payment_mode: paymentMode,
            items: cartItems.map((item) => ({
              menu_item_id: item.menu_item_id,
              quantity: item.quantity,
              special_instructions: item.special_instructions || "",
            })),
          };
      const order = await createPublicOrder(payload);
      clearCart();
      setNotes("");
      setPreview(null);
      setSelectedDiscountId(null);
      setAppliedPromoCode("");
      setPromoInput("");
      setSkipDiscount(false);
      setRedeemPointsInput("");
      setAppliedRedeemPoints(0);
      setPointsError("");
      setShowSummaryStep(false);
      onClose();
      onOrderPlaced(order);
    } catch (err) {
      const statusCode = err?.response?.status;
      if (statusCode === 401 || statusCode === 403) {
        clearLoyaltySession();
      }
      setError(extractOrderError(err));
    } finally {
      setSubmitting(false);
    }
  };

  const displayedSubtotal = preview ? Number(preview.subtotal) : subtotal;
  const displayedDiscount = preview ? Number(preview.discount_amount) : 0;
  const displayedPointsRedeemed = preview ? Number(preview.points_redeemed || 0) : 0;
  const displayedPointsDiscount = preview ? Number(preview.points_discount_amount || 0) : 0;
  const displayedNet = preview ? Number(preview.net_amount) : subtotal;
  const rewardSummary = preview?.reward_summary || loyaltyCustomer?.reward_summary || null;
  const completedOrdersCount =
    preview?.completed_orders_count ?? loyaltyCustomer?.completed_orders_count ?? 0;

  return (
    <>
      <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/50">
        <div className="flex h-full w-full max-w-md flex-col bg-white shadow-2xl">
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
            <div className="flex items-center gap-2">
              <ShoppingBag className="h-5 w-5 text-brand-600" />
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  {showSummaryStep ? "Order & Savings Summary" : "Your Cart"}
                </h2>
                {tableInfo && (
                  <p className="text-xs text-slate-500">Table {tableInfo.table_number}</p>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={handleClose}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto p-5">
            {error && (
              <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
                {error}
              </div>
            )}

            {loyaltyCustomer && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs text-emerald-900">
                    <ShieldCheck className="h-4 w-4 text-emerald-600" />
                    <div>
                      <p className="font-bold">
                        {loyaltyCustomer.orders_count > 0 || completedOrdersCount > 0
                          ? `Welcome back, ${loyaltyCustomer.full_name}!`
                          : loyaltyCustomer.full_name}
                      </p>
                      <p className="text-[11px] text-emerald-700">
                        Verified • {loyaltyCustomer.masked_mobile} • {completedOrdersCount}{" "}
                        completed order{completedOrdersCount === 1 ? "" : "s"}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setNameDraft(loyaltyCustomer.full_name || "");
                        setEditingName((v) => !v);
                      }}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-800 hover:underline"
                    >
                      <Edit3 className="h-3 w-3" />
                      Edit Name
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        clearLoyaltySession();
                        setPreview(null);
                        setShowSummaryStep(false);
                      }}
                      className="text-[11px] font-semibold text-slate-500 hover:text-red-600"
                    >
                      Switch
                    </button>
                  </div>
                </div>

                {editingName && (
                  <div className="mt-2 flex items-center gap-2">
                    <input
                      type="text"
                      value={nameDraft}
                      onChange={(e) => setNameDraft(e.target.value)}
                      className="flex-1 rounded-lg border border-emerald-300 bg-white px-2.5 py-1 text-xs"
                      placeholder="Update display name"
                    />
                    <button
                      type="button"
                      disabled={savingName}
                      onClick={handleSaveNameEdit}
                      className="rounded-lg bg-emerald-700 px-2.5 py-1 text-xs font-semibold text-white"
                    >
                      {savingName ? "..." : "Save"}
                    </button>
                  </div>
                )}
              </div>
            )}

            {cartItems.length === 0 ? (
              <p className="py-12 text-center text-sm text-slate-400">
                Your cart is empty. Add delicious items from the menu!
              </p>
            ) : showSummaryStep ? (
              <div className="space-y-4">
                {!loyaltyCustomer && isGuestMode && (
                  <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="font-bold text-slate-900">Guest Checkout (No OTP)</p>
                        <p className="text-[11px] text-slate-500">
                          Proceeding smoothly without registration.
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setShowOtpModal(true)}
                        className="rounded-lg bg-brand-600 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-brand-700"
                      >
                        Login with OTP Instead
                      </button>
                    </div>
                    <input
                      type="text"
                      maxLength={100}
                      value={guestName}
                      onChange={(e) => setGuestName(e.target.value)}
                      placeholder="Your name for table ticket (optional, defaults to Guest)"
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs focus:border-brand-500 focus:outline-none"
                    />
                  </div>
                )}

                {/* Eligible Loyalty & Promotional Offers (Single Best Auto-Applied, No Stacking) */}
                {loyaltyCustomer && (
                <div className="space-y-2.5 rounded-xl border border-indigo-200 bg-indigo-50/50 p-3.5">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-bold text-indigo-900">
                      <BadgePercent className="h-4 w-4 text-indigo-600" />
                      Automatic Loyalty Offers (Best 1 Applied)
                    </span>
                    {loadingPreview && (
                      <span className="text-[11px] text-indigo-600">Calculating...</span>
                    )}
                  </div>

                  <p className="text-[11px] text-indigo-800/80">
                    Eligible customer offers apply automatically after OTP verification—no coupon code needed.
                  </p>

                  <form onSubmit={handleApplyPromo} className="flex gap-2">
                    <div className="relative flex-1">
                      <Tag className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
                      <input
                        type="text"
                        value={promoInput}
                        onChange={(e) => setPromoInput(e.target.value.toUpperCase())}
                        placeholder="Optional promo code"
                        className="w-full rounded-lg border border-indigo-200 bg-white py-1.5 pl-8 pr-2.5 font-mono text-xs uppercase focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={loadingPreview}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                    >
                      Apply
                    </button>
                  </form>

                  {promoError && (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs font-medium text-red-700">
                      {promoError}
                    </div>
                  )}

                  {preview?.eligible_discounts?.length > 0 ? (
                    <div className="space-y-1.5">
                      {preview.eligible_discounts.map((d) => {
                        const checked =
                          !skipDiscount && preview.applied_discount?.id === d.id;
                        return (
                          <label
                            key={d.id}
                            className={`flex cursor-pointer items-start justify-between gap-2 rounded-lg border p-2.5 text-xs transition ${
                              checked
                                ? "border-emerald-400 bg-white shadow-sm"
                                : "border-indigo-100 bg-white/70 hover:bg-white"
                            }`}
                          >
                            <div className="flex items-start gap-2">
                              <input
                                type="radio"
                                name="selected_discount"
                                checked={checked}
                                onChange={() => handleSelectOffer(d.id)}
                                className="mt-0.5 text-emerald-600"
                              />
                              <div>
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="font-bold text-slate-900">{d.name}</span>
                                  {d.is_best && (
                                    <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                                      <Sparkles className="h-2.5 w-2.5" />
                                      Best Offer
                                    </span>
                                  )}
                                </div>
                                {d.description && (
                                  <p className="mt-0.5 text-[11px] text-slate-500">
                                    {d.description}
                                  </p>
                                )}
                                {d.valid_until && (
                                  <p className="mt-0.5 text-[10px] font-medium text-slate-400">
                                    Valid until{" "}
                                    {new Date(d.valid_until).toLocaleDateString("en-IN", {
                                      day: "numeric",
                                      month: "short",
                                      year: "numeric",
                                    })}
                                  </p>
                                )}
                              </div>
                            </div>
                            <span className="whitespace-nowrap font-bold text-emerald-700">
                              -{formatCurrency(d.savings)}
                            </span>
                          </label>
                        );
                      })}

                      <label className="flex cursor-pointer items-center gap-2 px-1 pt-1 text-[11px] text-slate-500">
                        <input
                          type="radio"
                          name="selected_discount"
                          checked={skipDiscount}
                          onChange={() => handleSelectOffer("NONE")}
                        />
                        <span>Checkout without applying a discount</span>
                      </label>
                    </div>
                  ) : (
                    !loadingPreview && (
                      <p className="text-[11px] text-slate-600">
                        No eligible Admin-configured offers apply to this order (full payable amount applies).
                      </p>
                    )
                  )}
                </div>

                )}

                {/* Loyalty Reward Points Redemption */}
                {loyaltyCustomer && rewardSummary?.is_enabled && (
                  <div className="space-y-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-bold text-amber-950">
                        <Award className="h-4 w-4 text-amber-600" />
                        Reward Points Redemption
                      </span>
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-bold text-amber-900">
                        <Coins className="h-3 w-3" />
                        {rewardSummary.available_points} pts ({formatCurrency(rewardSummary.available_rupee_value)})
                      </span>
                    </div>

                    <p className="text-[11px] text-amber-800">
                      1 pt = {formatCurrency(rewardSummary.config?.point_value_rupees || 1)} • Min:{" "}
                      {rewardSummary.config?.min_redemption_points ?? 0} pts
                      {rewardSummary.config?.max_redemption_points_per_order
                        ? ` • Max/order: ${rewardSummary.config.max_redemption_points_per_order} pts`
                        : ""}
                    </p>

                    {!allowStacking && (
                      <p className="text-[11px] text-slate-600">
                        Coupons/automatic offers and reward points cannot be stacked on the same order.
                      </p>
                    )}

                    {pointsError && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs font-medium text-red-700">
                        {pointsError}
                      </div>
                    )}

                    {rewardSummary.available_points >= (rewardSummary.config?.min_redemption_points || 0) &&
                    rewardSummary.available_points > 0 ? (
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="number"
                          min={0}
                          max={rewardSummary.available_points}
                          value={redeemPointsInput}
                          onChange={(e) => setRedeemPointsInput(e.target.value)}
                          placeholder="Enter points"
                          className="w-28 rounded-lg border border-amber-300 bg-white px-2.5 py-1.5 text-xs font-semibold"
                        />
                        <button
                          type="button"
                          disabled={loadingPreview}
                          onClick={() => handleApplyRewardPoints(redeemPointsInput)}
                          className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-amber-700 disabled:opacity-60"
                        >
                          Redeem Points
                        </button>
                        <button
                          type="button"
                          disabled={loadingPreview}
                          onClick={() => {
                            const pointVal = Math.max(0.01, Number(rewardSummary.config?.point_value_rupees || 1));
                            const baseForPts = allowStacking
                              ? Math.max(0, displayedSubtotal - displayedDiscount)
                              : displayedSubtotal;
                            const maxByBill = Math.floor(baseForPts / pointVal);
                            const maxByCap = rewardSummary.config?.max_redemption_points_per_order || maxByBill;
                            const bestPts = Math.min(rewardSummary.available_points, maxByCap, maxByBill);
                            handleApplyRewardPoints(bestPts);
                          }}
                          className="rounded-lg border border-amber-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                        >
                          Max
                        </button>
                        {displayedPointsRedeemed > 0 && (
                          <button
                            type="button"
                            disabled={loadingPreview}
                            onClick={() => handleApplyRewardPoints(0)}
                            className="text-[11px] font-semibold text-rose-600 hover:underline"
                          >
                            Clear
                          </button>
                        )}
                      </div>
                    ) : (
                      <p className="text-[11px] text-slate-500">
                        Collect at least {rewardSummary.config?.min_redemption_points || 0} points on paid orders to unlock redemption.
                      </p>
                    )}
                  </div>
                )}

                {/* Order Breakdown */}
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs font-bold uppercase tracking-wide text-slate-500">
                    Review Before Submitting
                  </p>
                  <div className="mt-3 divide-y divide-slate-200 text-sm">
                    {cartItems.map((item) => (
                      <div key={item.menu_item_id} className="flex justify-between py-2">
                        <div>
                          <p className="font-semibold text-slate-800">
                            {item.quantity}x {item.name}
                          </p>
                          <p className="text-xs text-slate-500">
                            {formatCurrency(item.price)} each
                          </p>
                          {item.special_instructions && (
                            <p className="text-xs italic text-slate-500">
                              Note: {item.special_instructions}
                            </p>
                          )}
                        </div>
                        <span className="font-semibold text-slate-900">
                          {formatCurrency(item.price * item.quantity)}
                        </span>
                      </div>
                    ))}
                  </div>

                  {notes.trim() && (
                    <div className="mt-3 border-t border-slate-200 pt-2 text-xs text-slate-600">
                      <strong>Kitchen Note:</strong> {notes}
                    </div>
                  )}

                  <div className="mt-3 space-y-1.5 border-t border-slate-200 pt-3 text-xs">
                    <div className="flex justify-between text-slate-600">
                      <span>Food Subtotal</span>
                      <span>{formatCurrency(displayedSubtotal)}</span>
                    </div>
                    {displayedDiscount > 0 && preview?.applied_discount && (
                      <div className="flex justify-between font-semibold text-emerald-700">
                        <span>Discount ({preview.applied_discount.name})</span>
                        <span>-{formatCurrency(displayedDiscount)}</span>
                      </div>
                    )}
                    {displayedPointsDiscount > 0 && (
                      <div className="flex justify-between font-semibold text-amber-700">
                        <span>Reward Points ({displayedPointsRedeemed} pts)</span>
                        <span>-{formatCurrency(displayedPointsDiscount)}</span>
                      </div>
                    )}
                    <div className="flex items-center justify-between pt-1 text-base font-bold text-slate-900">
                      <span>Net Total (Pre-GST)</span>
                      <span>{formatCurrency(displayedNet)}</span>
                    </div>
                  </div>
                </div>

                {/* Payment Mode Selection (ORDER_TIME vs AFTER_MEAL) */}
                <div className="space-y-2 rounded-xl border border-slate-200 bg-white p-3.5 text-xs">
                  <p className="font-bold uppercase tracking-wide text-slate-500">
                    Payment Mode
                  </p>
                  <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-slate-200 p-2.5 hover:bg-slate-50">
                    <input
                      type="radio"
                      name="payment_mode"
                      checked={paymentMode === "AFTER_MEAL"}
                      onChange={() => setPaymentMode("AFTER_MEAL")}
                      className="mt-0.5"
                    />
                    <div>
                      <p className="font-bold text-slate-800">Pay After Meal (Consolidated Bill)</p>
                      <p className="text-[11px] text-slate-500">
                        Order multiple rounds and pay a single consolidated GST invoice when served.
                      </p>
                    </div>
                  </label>
                  <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-slate-200 p-2.5 hover:bg-slate-50">
                    <input
                      type="radio"
                      name="payment_mode"
                      checked={paymentMode === "ORDER_TIME"}
                      onChange={() => setPaymentMode("ORDER_TIME")}
                      className="mt-0.5"
                    />
                    <div>
                      <p className="font-bold text-slate-800">Pay at Order Time</p>
                      <p className="text-[11px] text-slate-500">
                        Pay this order now via online gateway; verified amount is auto-deducted from any consolidated bill.
                      </p>
                    </div>
                  </label>
                </div>

                <p className="text-xs text-slate-500">
                  Your order starts as <strong>PENDING</strong>. You can edit or cancel it from
                  My Orders until the kitchen accepts it.
                </p>
              </div>
            ) : (
              cartItems.map((item) => (
                <div
                  key={item.menu_item_id}
                  className="space-y-2 rounded-xl border border-slate-200 p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">{item.name}</p>
                      <p className="text-xs text-slate-500">
                        {formatCurrency(item.price)} × {item.quantity} ={" "}
                        <strong className="text-slate-700">
                          {formatCurrency(item.price * item.quantity)}
                        </strong>
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      <div className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-1.5 py-0.5">
                        <button
                          type="button"
                          onClick={() => updateQuantity(item.menu_item_id, item.quantity - 1)}
                          className="p-0.5 text-slate-600"
                        >
                          <Minus className="h-3.5 w-3.5" />
                        </button>
                        <span className="min-w-[1rem] text-center text-xs font-bold">
                          {item.quantity}
                        </span>
                        <button
                          type="button"
                          onClick={() => updateQuantity(item.menu_item_id, item.quantity + 1)}
                          className="p-0.5 text-slate-600"
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <button
                        type="button"
                        onClick={() => removeItem(item.menu_item_id)}
                        className="text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>

                  <input
                    type="text"
                    value={item.special_instructions}
                    onChange={(e) => updateInstructions(item.menu_item_id, e.target.value)}
                    placeholder="Special instructions (e.g. less spicy, no onions)"
                    className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs focus:border-brand-500 focus:bg-white focus:outline-none"
                  />
                </div>
              ))
            )}
          </div>

          {cartItems.length > 0 && (
            <div className="space-y-3 border-t border-slate-200 p-5">
              {!showSummaryStep ? (
                <>
                  <textarea
                    rows={2}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Order notes for the kitchen..."
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  />
                  <div className="flex items-center justify-between text-sm font-bold text-slate-900">
                    <span>Subtotal</span>
                    <span>{formatCurrency(subtotal)}</span>
                  </div>
                  <button
                    type="button"
                    onClick={handleProceedToReview}
                    className="w-full rounded-xl bg-brand-600 py-3 text-sm font-bold text-white shadow-sm hover:bg-brand-700"
                  >
                    {loyaltyCustomer || isGuestMode
                      ? "Review Order Summary"
                      : "Choose Guest or OTP Login"}
                  </button>
                </>
              ) : (
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => setShowSummaryStep(false)}
                    className="w-1/3 rounded-xl border border-slate-300 py-3 text-xs font-bold text-slate-700 hover:bg-slate-50"
                  >
                    Back
                  </button>
                  <button
                    type="button"
                    disabled={submitting || loadingPreview}
                    onClick={handlePlaceOrder}
                    className="flex w-2/3 items-center justify-center gap-2 rounded-xl bg-emerald-600 py-3 text-sm font-bold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-60"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    {submitting ? "Placing Order..." : `Confirm (${formatCurrency(displayedNet)})`}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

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
          setShowSummaryStep(true);
        }}
      />

      <OtpVerificationModal
        isOpen={showOtpModal}
        qrToken={qrToken}
        onClose={() => setShowOtpModal(false)}
        onVerified={handleOtpSuccess}
      />
    </>
  );
}
