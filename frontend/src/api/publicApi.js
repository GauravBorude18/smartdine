import axiosClient from "./axiosClient";

export const resolveTableQR = async (qrToken) => {
  const { data } = await axiosClient.get(`/public/tables/${qrToken}/`);
  return data;
};

export const fetchPublicMenu = async (params = {}) => {
  const { data } = await axiosClient.get("/public/menu/", { params });
  return data;
};

export const fetchPublicOrders = async (qrToken) => {
  const { data } = await axiosClient.get("/public/orders/", {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const createPublicOrder = async (payload) => {
  const { data } = await axiosClient.post("/public/orders/", payload);
  return data;
};

export const updatePublicOrder = async (orderId, payload, qrToken = "") => {
  const { data } = await axiosClient.patch(`/public/orders/${orderId}/`, payload, {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const cancelPublicOrder = async (orderId, qrToken = "") => {
  const { data } = await axiosClient.delete(`/public/orders/${orderId}/`, {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const cancelUnavailableOrderItem = async (orderId, itemId, qrToken = "") => {
  const { data } = await axiosClient.post(
    `/public/orders/${orderId}/items/${itemId}/cancel/`,
    {},
    { params: qrToken ? { qr_token: qrToken } : {} }
  );
  return data;
};

export const replaceUnavailableOrderItem = async (
  orderId,
  itemId,
  replacementMenuItemId,
  qrToken = ""
) => {
  const { data } = await axiosClient.post(
    `/public/orders/${orderId}/items/${itemId}/replace/`,
    { replacement_menu_item_id: replacementMenuItemId },
    { params: qrToken ? { qr_token: qrToken } : {} }
  );
  return data;
};
