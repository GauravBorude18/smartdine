import axiosClient from "./axiosClient";

export const fetchRestaurantSettings = async () => {
  const { data } = await axiosClient.get("/billing/settings/");
  return data;
};

export const updateRestaurantSettings = async (payload) => {
  const { data } = await axiosClient.put("/billing/settings/", payload);
  return data;
};

export const fetchAdminInvoices = async (params = {}) => {
  const { data } = await axiosClient.get("/billing/invoices/", { params });
  return data;
};

export const createOrConsolidateInvoice = async (payload) => {
  const { data } = await axiosClient.post("/billing/invoices/", payload);
  return data;
};

export const recordAdminPayment = async (invoiceId, payload) => {
  const { data } = await axiosClient.post(`/billing/invoices/${invoiceId}/payments/`, payload);
  return data;
};

export const recordAdminRefund = async (invoiceId, payload) => {
  const { data } = await axiosClient.post(`/billing/invoices/${invoiceId}/refund/`, payload);
  return data;
};

export const fetchPaymentAlerts = async () => {
  const { data } = await axiosClient.get("/billing/alerts/");
  return data;
};

export const openAuthenticatedInvoicePdf = async (invoiceId, format = "a4") => {
  const response = await axiosClient.get(`/billing/invoices/${invoiceId}/pdf/`, {
    params: { format },
    responseType: "blob",
  });
  const blobUrl = window.URL.createObjectURL(
    new Blob([response.data], { type: "application/pdf" })
  );
  window.open(blobUrl, "_blank", "noopener,noreferrer");
  setTimeout(() => window.URL.revokeObjectURL(blobUrl), 60000);
};

// Customer billing & payment endpoints
export const fetchCustomerInvoices = async (qrToken) => {
  const { data } = await axiosClient.get("/public/billing/invoices/", {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const consolidateCustomerTableBill = async (qrToken) => {
  const { data } = await axiosClient.post(
    "/public/billing/invoices/",
    {},
    { params: qrToken ? { qr_token: qrToken } : {} }
  );
  return data;
};

export const createRazorpayOrder = async (payload, qrToken = "") => {
  const { data } = await axiosClient.post("/public/billing/razorpay/create-order/", payload, {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const verifyRazorpayPayment = async (payload, qrToken = "") => {
  const { data } = await axiosClient.post("/public/billing/razorpay/verify/", payload, {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};
