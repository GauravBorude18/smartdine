import {
  AlertTriangle,
  ArrowLeft,
  ArrowRightLeft,
  CheckCircle2,
  CreditCard,
  Info,
  Pencil,
  Printer,
  Receipt,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  consolidateCustomerTableBill,
  createRazorpayOrder,
  fetchCustomerInvoices,
  verifyRazorpayPayment,
} from "../../api/billingApi";
import {
  cancelPublicOrder,
  cancelUnavailableOrderItem,
  fetchPublicOrders,
} from "../../api/publicApi";
import Loader from "../../components/common/Loader";
import StatusBadge from "../../components/common/StatusBadge";
import CustomerRewardsCard from "../../components/customer/CustomerRewardsCard";
import EditOrderModal from "../../components/customer/EditOrderModal";
import OrderStatusTracker from "../../components/customer/OrderStatusTracker";
import ReplaceItemModal from "../../components/customer/ReplaceItemModal";
import { createPublicServiceRequest, fetchPublicServiceRequests } from "../../api/waiterApi";
import { useCart } from "../../context/CartContext";
import { useSmartDineSocket } from "../../hooks/useSmartDineSocket";
import { formatCurrency } from "../../utils/formatCurrency";

function loadRazorpayCheckoutScript() {
  return new Promise((resolve) => {
    if (window.Razorpay) {
      resolve(true);
      return;
    }
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.onload = () => resolve(true);
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

export default function CustomerOrdersPage() {
  const { qrToken } = useParams();
  const { tableInfo, loyaltyCustomer, initTableSession, completeTableSession } = useCart();

  const [orders, setOrders] = useState([]);
  const [invoices, setInvoices] = useState([]);
  const [settledInvoice, setSettledInvoice] = useState(null);
  const [sessionCompleted, setSessionCompleted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [editingOrder, setEditingOrder] = useState(null);
  const [confirmCancelOrder, setConfirmCancelOrder] = useState(null);
  const [cancelling, setCancelling] = useState(false);
  const [cancelItemTarget, setCancelItemTarget] = useState(null);
  const [cancellingItem, setCancellingItem] = useState(false);
  const [replaceItemTarget, setReplaceItemTarget] = useState(null);
  const [payingTarget, setPayingTarget] = useState(null);
  const [consolidating, setConsolidating] = useState(false);
  const [gatewayNotice, setGatewayNotice] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [error, setError] = useState("");
  const [serviceRequests, setServiceRequests] = useState([]);
  const [assistType, setAssistType] = useState("WATER");
  const [assistMsg, setAssistMsg] = useState("");
  const [sendingAssist, setSendingAssist] = useState(false);

  const settledRef = useRef(null);
  settledRef.current = settledInvoice;

  const loadAll = useCallback(async () => {
    if (sessionCompleted) {
      setLoading(false);
      return;
    }
    try {
      const orderData = await fetchPublicOrders(qrToken);
      const list = Array.isArray(orderData) ? orderData : [];
      setOrders(list);
      fetchPublicServiceRequests(qrToken)
        .then((reqs) => setServiceRequests(Array.isArray(reqs) ? reqs : []))
        .catch(() => {});
      if (
        localStorage.getItem("smartdine_loyalty_session") ||
        list.some((o) => o.status === "SERVED" || o.invoice)
      ) {
        try {
          const invData = await fetchCustomerInvoices(qrToken);
          setInvoices(Array.isArray(invData) ? invData : []);
        } catch (_invErr) {
          if (!settledRef.current) {
            setInvoices([]);
          }
        }
      }
    } catch (err) {
      const code = err?.response?.status;
      if (!settledRef.current && (code === 401 || code === 403 || code === 404)) {
        setOrders([]);
      }
    } finally {
      setLoading(false);
    }
  }, [qrToken, sessionCompleted]);

  useEffect(() => {
    const boot = async () => {
      if (
        !sessionCompleted &&
        qrToken &&
        (!tableInfo || !localStorage.getItem("smartdine_guest_session"))
      ) {
        await initTableSession(qrToken);
      }
      await loadAll();
    };
    boot();
    const interval = setInterval(() => {
      loadAll();
    }, 5000);
    const onFocusOrVisible = () => {
      if (document.visibilityState !== "hidden") {
        loadAll();
      }
    };
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);
    return () => {
      clearInterval(interval);
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
    };
  }, [qrToken, loyaltyCustomer?.id, sessionCompleted, loadAll]);

  useSmartDineSocket({
    mode: "customer",
    qrToken,
    enabled: !sessionCompleted && Boolean(qrToken),
    onEvent: () => loadAll(),
  });

  const handleSendAssistance = async (e) => {
    e.preventDefault();
    if (sendingAssist) return;
    setSendingAssist(true);
    setError("");
    try {
      await createPublicServiceRequest({
        qr_token: qrToken,
        request_type: assistType,
        message: assistMsg,
        order_id: activeNonCancelledOrders[0]?.id || null,
        customer_name: loyaltyCustomer?.full_name || activeNonCancelledOrders[0]?.customer_name || "Guest",
      });
      setAssistMsg("");
      setSuccessMessage("Your Waiter has been notified!");
      await loadAll();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not send table assistance request.");
    } finally {
      setSendingAssist(false);
    }
  };

  const handleEditSaved = async (updatedOrder, raceError = "") => {
    if (updatedOrder) {
      setEditingOrder(null);
      setError("");
      setSuccessMessage(`Order ${updatedOrder.order_number} updated successfully.`);
      await loadAll();
      return;
    }
    if (raceError) {
      setError(raceError);
      setEditingOrder(null);
      await loadAll();
    }
  };

  const handleConfirmCancel = async () => {
    if (!confirmCancelOrder || cancelling) return;
    setCancelling(true);
    setError("");
    setSuccessMessage("");
    try {
      const resp = await cancelPublicOrder(confirmCancelOrder.id, qrToken);
      setConfirmCancelOrder(null);
      setSuccessMessage(resp?.detail || "Order cancelled successfully");
      await loadAll();
    } catch (err) {
      setConfirmCancelOrder(null);
      setError(err.response?.data?.detail || "Unable to cancel order.");
      await loadAll();
    } finally {
      setCancelling(false);
    }
  };

  const handleConfirmCancelItem = async () => {
    if (!cancelItemTarget || cancellingItem) return;
    setCancellingItem(true);
    setError("");
    setSuccessMessage("");
    try {
      const resp = await cancelUnavailableOrderItem(
        cancelItemTarget.order.id,
        cancelItemTarget.item.id,
        qrToken
      );
      setCancelItemTarget(null);
      const refundMsg =
        resp?.resolution?.adjustment_status === "REFUND_PENDING"
          ? ` Paid excess of ${formatCurrency(resp.resolution.adjustment_amount)} flagged for verified Admin refund.`
          : "";
      setSuccessMessage(`${resp?.detail || "Item cancelled."}${refundMsg}`);
      await loadAll();
    } catch (err) {
      setCancelItemTarget(null);
      setError(err.response?.data?.detail || "Unable to cancel unavailable item.");
      await loadAll();
    } finally {
      setCancellingItem(false);
    }
  };

  const handleItemReplaced = async (resp) => {
    setReplaceItemTarget(null);
    setError("");
    const res = resp?.resolution;
    const adjNote =
      res?.adjustment_status === "REFUND_PENDING"
        ? ` Excess payment of ${formatCurrency(res.adjustment_amount)} flagged for Admin refund review.`
        : res?.adjustment_status === "ADDITIONAL_DUE"
          ? ` Bill increased by ${formatCurrency(res.adjustment_amount)} before GST.`
          : "";
    setSuccessMessage(`${resp?.detail || "Replacement confirmed."}${adjNote}`);
    await loadAll();
  };

  const handleConsolidateBill = async () => {
    setConsolidating(true);
    setError("");
    setSuccessMessage("");
    try {
      const inv = await consolidateCustomerTableBill(qrToken);
      setSuccessMessage(`Consolidated GST invoice ${inv.invoice_number} ready.`);
      await loadAll();
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to consolidate table orders yet.");
    } finally {
      setConsolidating(false);
    }
  };

  const handlePayNow = async ({ invoiceId = null, orderId = null }) => {
    const key = invoiceId ? `inv-${invoiceId}` : `ord-${orderId}`;
    setPayingTarget(key);
    setError("");
    setGatewayNotice("");
    setSuccessMessage("");

    try {
      const gw = await createRazorpayOrder(
        {
          ...(invoiceId ? { invoice_id: invoiceId } : {}),
          ...(orderId ? { order_id: orderId } : {}),
        },
        qrToken
      );

      if (!gw.gateway_configured) {
        setGatewayNotice(
          gw.detail ||
            "Online gateway is in placeholder mode. Please settle via Cash, UPI, or Card at the counter."
        );
        return;
      }

      const loaded = await loadRazorpayCheckoutScript();
      if (!loaded) {
        setError("Failed to load Razorpay Checkout script. Please try again.");
        return;
      }

      const rzp = new window.Razorpay({
        key: gw.key_id,
        amount: gw.amount,
        currency: gw.currency,
        name: tableInfo ? `SmartDine • Table ${tableInfo.table_number}` : "SmartDine",
        description: invoiceId ? `Invoice Payment` : `Order Payment`,
        order_id: gw.gateway_order_id,
        handler: async (response) => {
          try {
            const verifyRes = await verifyRazorpayPayment(
              {
                razorpay_order_id: response.razorpay_order_id,
                razorpay_payment_id: response.razorpay_payment_id,
                razorpay_signature: response.razorpay_signature,
              },
              qrToken
            );
            const verifiedInv = verifyRes?.invoice;
            if (
              verifiedInv?.payment_status === "PAID" &&
              verifiedInv?.bill_status === "COMPLETED"
            ) {
              setSettledInvoice(verifiedInv);
              setInvoices([verifiedInv]);
              setSessionCompleted(true);
              completeTableSession();
              setSuccessMessage(
                "Payment Received & Verified — Bill Completed! Thank you for dining with us."
              );
            } else {
              setSuccessMessage("Payment Received & Verified! Thank you.");
              await loadAll();
            }
          } catch (verErr) {
            setError(verErr.response?.data?.detail || "Payment signature verification failed.");
          }
        },
      });
      rzp.on("payment.failed", (resp) => {
        setError(
          resp?.error?.description ||
            "Payment failed or cancelled. Your table session and order remain active."
        );
      });
      rzp.open();
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to initiate online payment.");
    } finally {
      setPayingTarget(null);
    }
  };

  const activeNonCancelledOrders = orders.filter(
    (o) => !["CANCELLED", "REJECTED"].includes(o.status)
  );
  const unbilledOrders = activeNonCancelledOrders.filter(
    (o) => o.status === "SERVED" && !o.invoice
  );
  const displayInvoices = settledInvoice ? [settledInvoice] : invoices;
  const unpaidInvoices = displayInvoices.filter((inv) => Number(inv.outstanding_amount) > 0);
  const unavailableAlerts = orders.flatMap((ord) =>
    (ord.items || [])
      .filter((it) => it.item_status === "UNAVAILABLE")
      .map((it) => ({ order: ord, item: it }))
  );

  return (
    <div className="min-h-screen bg-slate-50 pb-12">
      <header className="no-print sticky top-0 z-30 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-4 py-3">
          <Link
            to={`/m/${qrToken}`}
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-700 hover:text-brand-600"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Menu
          </Link>
          {tableInfo && (
            <span className="rounded-full bg-brand-50 px-3 py-1 text-xs font-bold text-brand-700">
              Table {tableInfo.table_number}
            </span>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-3xl space-y-5 px-4 py-6">
        <div className="no-print flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-xl font-bold text-slate-900">Your Orders &amp; Bills</h1>
          <div className="flex gap-2">
            {unbilledOrders.length > 0 && loyaltyCustomer && (
              <button
                type="button"
                disabled={consolidating}
                onClick={handleConsolidateBill}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                <Receipt className="h-3.5 w-3.5" />
                {consolidating ? "Generating..." : "Generate Consolidated Bill"}
              </button>
            )}
            <button
              type="button"
              onClick={loadAll}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        <CustomerRewardsCard
          qrToken={qrToken}
          loyaltyCustomer={loyaltyCustomer}
          refreshKey={settledInvoice?.id || invoices.length + orders.length}
        />

        {!sessionCompleted && (
          <section className="no-print rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-900">Need Waiter Assistance?</h2>
              <span className="text-xs text-slate-500">Instant live table alert</span>
            </div>
            <form onSubmit={handleSendAssistance} className="flex flex-col gap-2 sm:flex-row">
              <select
                value={assistType}
                onChange={(e) => setAssistType(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold text-slate-800"
              >
                <option value="WATER">Water Request</option>
                <option value="EXTRA_FOOD">Extra Food Request</option>
                <option value="ADDITIONAL_ITEM">Additional Item Request</option>
                <option value="ORDER_DELAY">Order Delay Inquiry</option>
                <option value="GENERAL_ASSISTANCE">General Assistance</option>
              </select>
              <input
                type="text"
                value={assistMsg}
                onChange={(e) => setAssistMsg(e.target.value)}
                placeholder="Optional note for your waiter..."
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
              <button
                type="submit"
                disabled={sendingAssist}
                className="rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700 disabled:opacity-60"
              >
                {sendingAssist ? "Sending..." : "Call Waiter"}
              </button>
            </form>
            {serviceRequests.length > 0 && (
              <div className="space-y-1.5 border-t border-slate-100 pt-2">
                {serviceRequests.slice(0, 3).map((sr) => (
                  <div key={sr.id} className="flex items-center justify-between gap-2 text-xs text-slate-600">
                    <span>
                      <strong>{sr.request_type_label}</strong>
                      {sr.message ? `: ${sr.message}` : ""}
                      {sr.resolution_notes ? ` (${sr.resolution_notes})` : ""}
                    </span>
                    <StatusBadge value={sr.status} />
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {unavailableAlerts.length > 0 && (
          <div className="no-print space-y-2 rounded-xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950 shadow-sm">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <div className="space-y-1">
                <p className="font-bold">
                  Action Required: {unavailableAlerts.length} item
                  {unavailableAlerts.length === 1 ? "" : "s"} marked unavailable by Kitchen
                </p>
                <p className="text-amber-800">
                  Choose whether to <strong>Replace Item</strong> with an available dish or{" "}
                  <strong>Cancel Item</strong> below. Your other items remain active.
                </p>
                <ul className="list-disc space-y-0.5 pl-4 text-amber-900">
                  {unavailableAlerts.map(({ order, item }) => (
                    <li key={item.id}>
                      <strong>
                        {item.quantity}x {item.item_name_snapshot}
                      </strong>{" "}
                      ({order.order_number}) —{" "}
                      {item.unavailable_reason_label || item.unavailable_reason}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        )}

        {unpaidInvoices.length > 0 && (
          <div className="no-print flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <div>
              <p className="font-bold">
                Payment Due:{" "}
                {formatCurrency(
                  unpaidInvoices.reduce((s, inv) => s + Number(inv.outstanding_amount), 0)
                )}
              </p>
              <p className="text-amber-800">
                Your order has been served. Review your GST invoice below and click Pay Now or pay at the counter.
              </p>
            </div>
          </div>
        )}

        {gatewayNotice && (
          <div className="no-print flex items-start gap-2 rounded-xl border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
            <span>{gatewayNotice}</span>
          </div>
        )}

        {successMessage && (
          <div className="no-print flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            <span>{successMessage}</span>
          </div>
        )}

        {error && (
          <div className="no-print rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
            {error}
          </div>
        )}

        {/* Invoices Section */}
        {displayInvoices.length > 0 && (
          <section className="space-y-3">
            <h2 className="text-sm font-bold uppercase tracking-wide text-slate-500">
              GST Invoices
            </h2>
            {displayInvoices.map((inv) => {
              const due = Number(inv.outstanding_amount);
              const isPaid = inv.payment_status === "PAID" && due === 0;
              return (
                <div
                  key={inv.id}
                  className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-bold text-slate-900">
                          {inv.invoice_number}
                        </span>
                        <StatusBadge value={inv.payment_status} />
                        <StatusBadge value={inv.bill_status} />
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        Table {inv.table_number_snapshot} • Orders:{" "}
                        {(inv.order_numbers_snapshot || []).join(", ")}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => window.print()}
                      className="no-print inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Printer className="h-3.5 w-3.5" />
                      Print Bill
                    </button>
                  </div>

                  <div className="space-y-1 text-xs">
                    <div className="flex justify-between text-slate-600">
                      <span>Subtotal</span>
                      <span>{formatCurrency(inv.subtotal)}</span>
                    </div>
                    {Number(inv.discount_amount) > 0 && (
                      <div className="flex justify-between text-emerald-700">
                        <span>Loyalty / Offer Discount</span>
                        <span>-{formatCurrency(inv.discount_amount)}</span>
                      </div>
                    )}
                    {Number(inv.points_discount_amount) > 0 && (
                      <div className="flex justify-between text-amber-700">
                        <span>Reward Points ({inv.points_redeemed} pts)</span>
                        <span>-{formatCurrency(inv.points_discount_amount)}</span>
                      </div>
                    )}
                    <div className="flex justify-between text-slate-600">
                      <span>Taxable Amount</span>
                      <span>{formatCurrency(inv.taxable_amount)}</span>
                    </div>
                    <div className="flex justify-between text-slate-600">
                      <span>CGST ({inv.cgst_rate}%)</span>
                      <span>{formatCurrency(inv.cgst_amount)}</span>
                    </div>
                    <div className="flex justify-between text-slate-600">
                      <span>SGST ({inv.sgst_rate}%)</span>
                      <span>{formatCurrency(inv.sgst_amount)}</span>
                    </div>
                    <div className="flex justify-between border-t border-slate-200 pt-2 text-sm font-bold text-slate-900">
                      <span>Grand Total (incl. GST)</span>
                      <span>{formatCurrency(inv.grand_total)}</span>
                    </div>
                    <div className="flex justify-between text-emerald-700">
                      <span>Already Paid</span>
                      <span>{formatCurrency(inv.paid_amount)}</span>
                    </div>
                    <div className="flex justify-between font-bold text-rose-700">
                      <span>Outstanding Due</span>
                      <span>{formatCurrency(inv.outstanding_amount)}</span>
                    </div>
                  </div>

                  {isPaid ? (
                    <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-bold text-emerald-800">
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                      <span>Payment Received — Bill Completed! Thank you for dining with us.</span>
                    </div>
                  ) : (
                    <div className="no-print flex flex-wrap items-center justify-end gap-2 pt-1">
                      <button
                        type="button"
                        disabled={payingTarget === `inv-${inv.id}`}
                        onClick={() => handlePayNow({ invoiceId: inv.id })}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-60"
                      >
                        <CreditCard className="h-4 w-4" />
                        {payingTarget === `inv-${inv.id}`
                          ? "Connecting..."
                          : `Pay Now (${formatCurrency(inv.outstanding_amount)})`}
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </section>
        )}

        {/* Individual Orders Section */}
        <section className="space-y-4">
          <h2 className="text-sm font-bold uppercase tracking-wide text-slate-500">
            Order Tickets
          </h2>
          {loading ? (
            <Loader label="Loading your orders..." />
          ) : orders.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center">
              <p className="text-sm text-slate-500">
                You haven&apos;t placed any orders at this table yet.
              </p>
              <Link
                to={`/m/${qrToken}`}
                className="mt-4 inline-block rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700"
              >
                Browse Menu
              </Link>
            </div>
          ) : (
            orders.map((order) => {
              const isPending = order.status === "PENDING" && order.can_modify;
              const isLockedByKitchen = ["ACCEPTED", "PREPARING", "READY", "SERVED"].includes(
                order.status
              );
              const showOrderTimePay =
                order.payment_mode === "ORDER_TIME" &&
                !order.invoice &&
                Number(order.prepaid_amount || 0) === 0 &&
                !["CANCELLED", "REJECTED"].includes(order.status);

              return (
                <div
                  key={order.id}
                  className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                    <div>
                      <p className="text-sm font-bold text-slate-900">{order.order_number}</p>
                      <p className="text-xs text-slate-500">
                        Table {order.table_number}
                        {order.customer_name ? ` • ${order.customer_name}` : ""} •{" "}
                        {order.payment_mode} • Placed{" "}
                        {new Date(order.created_at).toLocaleTimeString()}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-base font-bold text-slate-900">
                        {formatCurrency(order.net_amount)}
                      </p>
                      {Number(order.discount_amount) > 0 && (
                        <p className="text-[11px] font-semibold text-emerald-700">
                          Saved {formatCurrency(order.discount_amount)}
                          {order.applied_discount_name ? ` (${order.applied_discount_name})` : ""}
                        </p>
                      )}
                      {Number(order.points_discount_amount) > 0 && (
                        <p className="text-[11px] font-semibold text-amber-700">
                          Points Redeemed: -{formatCurrency(order.points_discount_amount)} (
                          {order.points_redeemed} pts)
                        </p>
                      )}
                      {Number(order.prepaid_amount || 0) > 0 && (
                        <p className="text-[11px] font-semibold text-blue-700">
                          Prepaid: {formatCurrency(order.prepaid_amount)}
                        </p>
                      )}
                    </div>
                  </div>

                  <OrderStatusTracker
                    status={order.status}
                    rejectionReason={order.rejection_reason}
                  />

                  <ul className="divide-y divide-slate-100 text-sm">
                    {order.items.map((item) => {
                      const isUnavail = item.item_status === "UNAVAILABLE";
                      const isCancelledOrReplaced = ["CANCELLED", "REPLACED"].includes(
                        item.item_status
                      );

                      return (
                        <li
                          key={item.id}
                          className={`py-2.5 ${
                            isUnavail
                              ? "my-1 rounded-xl border border-amber-300 bg-amber-50/70 px-3"
                              : isCancelledOrReplaced
                                ? "opacity-60"
                                : ""
                          }`}
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="min-w-0 flex-1 text-slate-700">
                              <span className={isCancelledOrReplaced ? "line-through" : ""}>
                                <strong>{item.quantity}x</strong> {item.item_name_snapshot}
                              </span>
                              {item.is_replacement && (
                                <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-bold text-indigo-800">
                                  <ArrowRightLeft className="h-2.5 w-2.5" />
                                  Replacement
                                  {Number(item.price_difference) !== 0
                                    ? ` (${Number(item.price_difference) > 0 ? "+" : "-"}${formatCurrency(
                                        Math.abs(Number(item.price_difference))
                                      )})`
                                    : ""}
                                </span>
                              )}
                              {item.item_status && item.item_status !== "ACTIVE" && (
                                <span className="ml-2 inline-block">
                                  <StatusBadge value={item.item_status} />
                                </span>
                              )}
                              {item.special_instructions && (
                                <span className="block text-xs text-slate-400">
                                  Note: {item.special_instructions}
                                </span>
                              )}
                            </div>
                            <span
                              className={`font-medium ${
                                isCancelledOrReplaced
                                  ? "text-slate-400 line-through"
                                  : "text-slate-900"
                              }`}
                            >
                              {formatCurrency(item.line_total)}
                            </span>
                          </div>

                          {isUnavail && (
                            <div className="mt-2.5 space-y-2 border-t border-amber-200/80 pt-2">
                              <p className="text-xs font-semibold text-amber-900">
                                Unavailable in kitchen:{" "}
                                {item.unavailable_reason_label || item.unavailable_reason}
                                {item.unavailable_remarks ? ` — "${item.unavailable_remarks}"` : ""}
                              </p>
                              <div className="no-print flex flex-wrap gap-2">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setError("");
                                    setSuccessMessage("");
                                    setReplaceItemTarget({ order, item });
                                  }}
                                  className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-brand-700"
                                >
                                  <ArrowRightLeft className="h-3.5 w-3.5" />
                                  Replace Item
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setError("");
                                    setSuccessMessage("");
                                    setCancelItemTarget({ order, item });
                                  }}
                                  className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-bold text-red-700 hover:bg-red-50"
                                >
                                  <XCircle className="h-3.5 w-3.5" />
                                  Cancel Item
                                </button>
                              </div>
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ul>

                  {order.notes && (
                    <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
                      <strong>Order Notes:</strong> {order.notes}
                    </p>
                  )}

                  {showOrderTimePay && loyaltyCustomer && (
                    <div className="no-print flex justify-end">
                      <button
                        type="button"
                        disabled={payingTarget === `ord-${order.id}`}
                        onClick={() => handlePayNow({ orderId: order.id })}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-emerald-700"
                      >
                        <CreditCard className="h-3.5 w-3.5" />
                        Pay Now (Order Time)
                      </button>
                    </div>
                  )}

                  {isPending && (
                    <div className="no-print flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-3">
                      <button
                        type="button"
                        onClick={() => {
                          setError("");
                          setSuccessMessage("");
                          setEditingOrder(order);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                        Edit Order
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setError("");
                          setSuccessMessage("");
                          setConfirmCancelOrder(order);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-semibold text-red-700 hover:bg-red-100"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Cancel Order
                      </button>
                    </div>
                  )}

                  {isLockedByKitchen && (
                    <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs font-medium text-amber-800">
                      <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                      <span>
                        Order is already accepted by the kitchen. Please contact restaurant staff.
                      </span>
                    </div>
                  )}

                  {order.status === "CANCELLED" && order.cancelled_at && (
                    <p className="text-xs text-slate-400">
                      Cancelled on {new Date(order.cancelled_at).toLocaleString()}
                    </p>
                  )}
                </div>
              );
            })
          )}
        </section>
      </main>

      <EditOrderModal
        order={editingOrder}
        qrToken={qrToken}
        onClose={() => setEditingOrder(null)}
        onSaved={handleEditSaved}
      />

      <ReplaceItemModal
        target={replaceItemTarget}
        qrToken={qrToken}
        onClose={() => setReplaceItemTarget(null)}
        onReplaced={handleItemReplaced}
      />

      {cancelItemTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-center gap-3 text-red-600">
              <AlertTriangle className="h-6 w-6 shrink-0" />
              <h3 className="text-base font-bold text-slate-900">
                Cancel {cancelItemTarget.item.item_name_snapshot}?
              </h3>
            </div>
            <p className="mt-3 text-sm text-slate-600">
              Only <strong>{cancelItemTarget.item.quantity}x {cancelItemTarget.item.item_name_snapshot}</strong>{" "}
              ({formatCurrency(cancelItemTarget.item.line_total)}) will be removed from{" "}
              <strong>{cancelItemTarget.order.order_number}</strong>. Other available items will continue
              preparing and your bill/GST will update automatically.
            </p>
            <div className="mt-5 flex gap-2">
              <button
                type="button"
                disabled={cancellingItem}
                onClick={() => setCancelItemTarget(null)}
                className="w-1/2 rounded-xl border border-slate-300 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50"
              >
                Back
              </button>
              <button
                type="button"
                disabled={cancellingItem}
                onClick={handleConfirmCancelItem}
                className="w-1/2 rounded-xl bg-red-600 py-2.5 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-60"
              >
                {cancellingItem ? "Cancelling..." : "Yes, Cancel Item"}
              </button>
            </div>
          </div>
        </div>
      )}

      {confirmCancelOrder && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-center gap-3 text-red-600">
              <AlertTriangle className="h-6 w-6 shrink-0" />
              <h3 className="text-base font-bold text-slate-900">
                Cancel Order {confirmCancelOrder.order_number}?
              </h3>
            </div>
            <p className="mt-3 text-sm text-slate-600">
              Are you sure you want to cancel this order?
            </p>
            <div className="mt-5 flex gap-2">
              <button
                type="button"
                disabled={cancelling}
                onClick={() => setConfirmCancelOrder(null)}
                className="w-1/2 rounded-xl border border-slate-300 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50"
              >
                Keep Order
              </button>
              <button
                type="button"
                disabled={cancelling}
                onClick={handleConfirmCancel}
                className="w-1/2 rounded-xl bg-red-600 py-2.5 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-60"
              >
                {cancelling ? "Cancelling..." : "Yes, Cancel Order"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
