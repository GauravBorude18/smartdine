import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import ProtectedRoute from "./components/common/ProtectedRoute";
import { AuthProvider } from "./context/AuthContext";
import { CartProvider } from "./context/CartContext";
import AdminBillingPage from "./pages/admin/AdminBillingPage";
import AdminDashboardPage from "./pages/admin/AdminDashboardPage";
import AdminDiscountsPage from "./pages/admin/AdminDiscountsPage";
import AdminMenuPage from "./pages/admin/AdminMenuPage";
import AdminOrdersPage from "./pages/admin/AdminOrdersPage";
import AdminServicePage from "./pages/admin/AdminServicePage";
import AdminTablesPage from "./pages/admin/AdminTablesPage";
import StaffLoginPage from "./pages/auth/StaffLoginPage";
import CustomerMenuPage from "./pages/customer/CustomerMenuPage";
import CustomerOrdersPage from "./pages/customer/CustomerOrdersPage";
import KitchenDashboardPage from "./pages/kitchen/KitchenDashboardPage";
import KitchenMenuControlPage from "./pages/kitchen/KitchenMenuControlPage";
import WaiterDashboardPage from "./pages/waiter/WaiterDashboardPage";

export default function App() {
  return (
    <AuthProvider>
      <CartProvider>
        <BrowserRouter>
          <Routes>
            {/* Customer QR Table Menu & Orders */}
            <Route path="/m/:qrToken" element={<CustomerMenuPage />} />
            <Route path="/m/:qrToken/orders" element={<CustomerOrdersPage />} />

            {/* Staff Authentication */}
            <Route path="/staff/login" element={<StaffLoginPage />} />

            {/* Admin Portal */}
            <Route element={<ProtectedRoute allowedRoles={["ADMIN"]} />}>
              <Route path="/admin" element={<AdminDashboardPage />} />
              <Route path="/admin/tables" element={<AdminTablesPage />} />
              <Route path="/admin/menu" element={<AdminMenuPage />} />
              <Route path="/admin/orders" element={<AdminOrdersPage />} />
              <Route path="/admin/service" element={<AdminServicePage />} />
              <Route path="/admin/discounts" element={<AdminDiscountsPage />} />
              <Route path="/admin/billing" element={<AdminBillingPage />} />
            </Route>

            {/* Waiter Service Portal */}
            <Route element={<ProtectedRoute allowedRoles={["WAITER"]} />}>
              <Route path="/waiter" element={<WaiterDashboardPage />} />
            </Route>

            {/* Kitchen Display System */}
            <Route element={<ProtectedRoute allowedRoles={["KITCHEN"]} />}>
              <Route path="/kitchen" element={<KitchenDashboardPage />} />
            </Route>
            <Route element={<ProtectedRoute allowedRoles={["KITCHEN", "ADMIN"]} />}>
              <Route path="/kitchen/menu" element={<KitchenMenuControlPage />} />
            </Route>

            {/* Default & Fallback Routes */}
            <Route path="/" element={<Navigate to="/staff/login" replace />} />
            <Route path="*" element={<CustomerMenuPage />} />
          </Routes>
        </BrowserRouter>
      </CartProvider>
    </AuthProvider>
  );
}
