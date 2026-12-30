import axiosClient from "./axiosClient";

export const fetchAdminOrders = async (params = {}) => {
  const { data } = await axiosClient.get("/admin/orders/", { params });
  return data;
};

export const fetchAdminItemResolutions = async (params = {}) => {
  const { data } = await axiosClient.get("/admin/item-resolutions/", { params });
  return data;
};

export const acknowledgeAdminItemResolution = async (resolutionId, payload) => {
  const { data } = await axiosClient.post(
    `/admin/item-resolutions/${resolutionId}/acknowledge-adjustment/`,
    payload
  );
  return data;
};
