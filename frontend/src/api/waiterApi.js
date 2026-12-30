import axiosClient from "./axiosClient";

export const fetchWaiterDashboard = async () => {
  const { data } = await axiosClient.get("/waiter/dashboard/");
  return data;
};

export const markOrderServedByWaiter = async (orderId) => {
  const { data } = await axiosClient.post(`/waiter/orders/${orderId}/serve/`);
  return data;
};

export const fetchWaiterServiceRequests = async (params = {}) => {
  const { data } = await axiosClient.get("/waiter/service-requests/", { params });
  return data;
};

export const createWaiterServiceRequest = async (payload) => {
  const { data } = await axiosClient.post("/waiter/service-requests/", payload);
  return data;
};

export const updateWaiterServiceRequest = async (requestId, payload) => {
  const { data } = await axiosClient.patch(`/waiter/service-requests/${requestId}/`, payload);
  return data;
};

export const fetchPublicServiceRequests = async (qrToken) => {
  const { data } = await axiosClient.get("/public/service-requests/", {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const createPublicServiceRequest = async (payload) => {
  const { data } = await axiosClient.post("/public/service-requests/", payload);
  return data;
};

export const createWaiterPaymentInquiry = async (payload) => {
  const { data } = await axiosClient.post("/waiter/payment-inquiries/", payload);
  return data;
};

export const createWaiterComplaint = async (payload) => {
  const { data } = await axiosClient.post("/waiter/complaints/", payload);
  return data;
};

export const updateWaiterComplaint = async (complaintId, payload) => {
  const { data } = await axiosClient.patch(`/waiter/complaints/${complaintId}/`, payload);
  return data;
};

export const startTableCleaning = async (tableId, notes = "") => {
  const { data } = await axiosClient.post(`/waiter/tables/${tableId}/cleaning/start/`, { notes });
  return data;
};

export const completeTableCleaning = async (tableId, notes = "") => {
  const { data } = await axiosClient.post(`/waiter/tables/${tableId}/cleaning/complete/`, { notes });
  return data;
};

export const fetchAdminServiceOverview = async () => {
  const { data } = await axiosClient.get("/admin/service/overview/");
  return data;
};

export const updateAdminComplaint = async (complaintId, payload) => {
  const { data } = await axiosClient.patch(`/admin/complaints/${complaintId}/`, payload);
  return data;
};

export const acknowledgePaymentInquiry = async (inquiryId) => {
  const { data } = await axiosClient.patch(`/admin/payment-inquiries/${inquiryId}/acknowledge/`);
  return data;
};
