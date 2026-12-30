import axiosClient from "./axiosClient";

export const fetchKitchenOrders = async (statusParam = "ALL") => {
  const { data } = await axiosClient.get("/kitchen/orders/", {
    params: statusParam ? { status: statusParam } : {},
  });
  return data;
};

export const updateKitchenOrderStatus = async (orderId, payload) => {
  const { data } = await axiosClient.patch(`/kitchen/orders/${orderId}/status/`, payload);
  return data;
};

export const markKitchenItemUnavailable = async (itemId, payload) => {
  const { data } = await axiosClient.post(`/kitchen/order-items/${itemId}/unavailable/`, payload);
  return data;
};

export const updateKitchenItemStatus = async (itemId, payload) => {
  const { data } = await axiosClient.patch(`/kitchen/order-items/${itemId}/status/`, payload);
  return data;
};
