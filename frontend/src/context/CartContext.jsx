import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { fetchCustomerProfile } from "../api/loyaltyApi";
import { resolveTableQR } from "../api/publicApi";

const CartContext = createContext(null);

function generateRequestId() {
  if (typeof window !== "undefined" && window.crypto?.randomUUID) {
    return window.crypto.randomUUID();
  }
  return `req_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
}

export function CartProvider({ children }) {
  const [qrToken, setQrToken] = useState("");
  const [tableInfo, setTableInfo] = useState(null);
  const [tableError, setTableError] = useState("");
  const [resolvingTable, setResolvingTable] = useState(false);

  const [guestSessionToken, setGuestSessionToken] = useState(
    () => localStorage.getItem("smartdine_guest_session") || ""
  );
  const [loyaltyCustomer, setLoyaltyCustomer] = useState(null);
  const [isGuestMode, setIsGuestMode] = useState(false);
  const [cartItems, setCartItems] = useState([]);
  const [checkoutRequestId, setCheckoutRequestId] = useState(() => generateRequestId());

  // Persist cart items and explicit guest mode per qrToken so switching tables doesn't mix carts.
  useEffect(() => {
    if (!qrToken) return;
    const saved = localStorage.getItem(`smartdine_cart_${qrToken}`);
    setCartItems(saved ? JSON.parse(saved) : []);
    setIsGuestMode(localStorage.getItem(`smartdine_guest_mode_${qrToken}`) === "1");
  }, [qrToken]);

  useEffect(() => {
    if (!qrToken) return;
    localStorage.setItem(`smartdine_cart_${qrToken}`, JSON.stringify(cartItems));
  }, [qrToken, cartItems]);

  const initTableSession = async (token) => {
    if (!token) return;
    setQrToken(token);
    setResolvingTable(true);
    setTableError("");
    const previousGuest = localStorage.getItem("smartdine_guest_session") || "";
    try {
      const data = await resolveTableQR(token);
      setTableInfo(data.table);
      localStorage.setItem("smartdine_guest_session", data.guest_session_token);
      setGuestSessionToken(data.guest_session_token);

      const hasLoyalty = Boolean(localStorage.getItem("smartdine_loyalty_session"));
      if (previousGuest !== data.guest_session_token) {
        localStorage.removeItem("smartdine_loyalty_session");
        setLoyaltyCustomer(null);
      } else if (hasLoyalty) {
        try {
          const profile = await fetchCustomerProfile(token);
          setLoyaltyCustomer(profile);
        } catch (_err) {
          localStorage.removeItem("smartdine_loyalty_session");
          setLoyaltyCustomer(null);
        }
      }
    } catch (err) {
      setTableInfo(null);
      setTableError(err.response?.data?.detail || "Invalid or inactive table QR code.");
    } finally {
      setResolvingTable(false);
    }
  };

  const enableGuestMode = () => {
    if (qrToken) {
      localStorage.setItem(`smartdine_guest_mode_${qrToken}`, "1");
    }
    setIsGuestMode(true);
  };

  const clearGuestMode = () => {
    if (qrToken) {
      localStorage.removeItem(`smartdine_guest_mode_${qrToken}`);
    }
    setIsGuestMode(false);
  };

  const setVerifiedLoyaltySession = ({ loyalty_session_token, customer }) => {
    if (loyalty_session_token) {
      localStorage.setItem("smartdine_loyalty_session", loyalty_session_token);
    }
    setLoyaltyCustomer(customer || null);
    clearGuestMode();
  };

  const clearLoyaltySession = () => {
    localStorage.removeItem("smartdine_loyalty_session");
    setLoyaltyCustomer(null);
  };

  const completeTableSession = () => {
    localStorage.removeItem("smartdine_guest_session");
    localStorage.removeItem("smartdine_loyalty_session");
    if (qrToken) {
      localStorage.removeItem(`smartdine_cart_${qrToken}`);
      localStorage.removeItem(`smartdine_guest_mode_${qrToken}`);
    }
    setGuestSessionToken("");
    setLoyaltyCustomer(null);
    setIsGuestMode(false);
    setCartItems([]);
  };

  const addItem = (menuItem) => {
    if (!menuItem || menuItem.is_available === false || menuItem.is_active === false) {
      return;
    }
    const isVeg = menuItem.food_type ? menuItem.food_type === "VEG" : menuItem.is_veg !== false;
    setCheckoutRequestId(generateRequestId());
    setCartItems((prev) => {
      const existing = prev.find((i) => i.menu_item_id === menuItem.id);
      if (existing) {
        return prev.map((i) =>
          i.menu_item_id === menuItem.id ? { ...i, quantity: Math.min(50, i.quantity + 1) } : i
        );
      }
      return [
        ...prev,
        {
          menu_item_id: menuItem.id,
          name: menuItem.name,
          price: Number(menuItem.price),
          is_veg: isVeg,
          quantity: 1,
          special_instructions: "",
        },
      ];
    });
  };

  const updateQuantity = (menuItemId, quantity) => {
    setCheckoutRequestId(generateRequestId());
    if (quantity <= 0) {
      setCartItems((prev) => prev.filter((i) => i.menu_item_id !== menuItemId));
      return;
    }
    const clamped = Math.min(50, quantity);
    setCartItems((prev) =>
      prev.map((i) => (i.menu_item_id === menuItemId ? { ...i, quantity: clamped } : i))
    );
  };

  const updateInstructions = (menuItemId, special_instructions) => {
    setCheckoutRequestId(generateRequestId());
    setCartItems((prev) =>
      prev.map((i) =>
        i.menu_item_id === menuItemId ? { ...i, special_instructions } : i
      )
    );
  };

  const removeItem = (menuItemId) => {
    setCheckoutRequestId(generateRequestId());
    setCartItems((prev) => prev.filter((i) => i.menu_item_id !== menuItemId));
  };

  const clearCart = () => {
    setCartItems([]);
    setCheckoutRequestId(generateRequestId());
    if (qrToken) {
      localStorage.removeItem(`smartdine_cart_${qrToken}`);
    }
  };

  const totals = useMemo(() => {
    const subtotal = cartItems.reduce((sum, item) => sum + item.price * item.quantity, 0);
    const totalCount = cartItems.reduce((sum, item) => sum + item.quantity, 0);
    return { subtotal, totalCount };
  }, [cartItems]);

  return (
    <CartContext.Provider
      value={{
        qrToken,
        tableInfo,
        tableError,
        resolvingTable,
        guestSessionToken,
        loyaltyCustomer,
        isGuestMode,
        enableGuestMode,
        clearGuestMode,
        setLoyaltyCustomer,
        setVerifiedLoyaltySession,
        clearLoyaltySession,
        completeTableSession,
        initTableSession,
        cartItems,
        checkoutRequestId,
        addItem,
        updateQuantity,
        updateInstructions,
        removeItem,
        clearCart,
        subtotal: totals.subtotal,
        totalCount: totals.totalCount,
      }}
    >
      {children}
    </CartContext.Provider>
  );
}

export function useCart() {
  const ctx = useContext(CartContext);
  if (!ctx) {
    throw new Error("useCart must be used inside a CartProvider");
  }
  return ctx;
}
