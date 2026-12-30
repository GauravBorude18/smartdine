import axiosClient from "./axiosClient";

export const fetchAdminDiscounts = async (params = {}) => {
  const { data } = await axiosClient.get("/admin/discounts/", { params });
  return data;
};

export const createAdminDiscount = async (payload) => {
  const { data } = await axiosClient.post("/admin/discounts/", payload);
  return data;
};

export const updateAdminDiscount = async (discountId, payload) => {
  const { data } = await axiosClient.patch(`/admin/discounts/${discountId}/`, payload);
  return data;
};

export const toggleAdminDiscount = async (discountId) => {
  const { data } = await axiosClient.patch(`/admin/discounts/${discountId}/toggle/`, {});
  return data;
};

export const deleteAdminDiscount = async (discountId) => {
  const { data } = await axiosClient.delete(`/admin/discounts/${discountId}/`);
  return data;
};

export const fetchDiscountUsages = async ({ discountId = null, status = "" } = {}) => {
  const path = discountId ? `/admin/discounts/${discountId}/usages/` : "/admin/discount-usages/";
  const { data } = await axiosClient.get(path, {
    params: status ? { status } : {},
  });
  return data;
};

export const fetchCouponAnalytics = async ({ period = "all", discountId = null } = {}) => {
  const params = { period };
  if (discountId) {
    params.discount_id = discountId;
  }
  const { data } = await axiosClient.get("/admin/coupon-analytics/", { params });
  return data;
};

export const downloadCouponAnalyticsReport = async ({
  format = "pdf",
  period = "all",
  discountId = null,
} = {}) => {
  const params = { format, period };
  if (discountId) {
    params.discount_id = discountId;
  }
  const response = await axiosClient.get("/admin/coupon-analytics/export/", {
    params,
    responseType: "blob",
  });
  const ext = format === "pdf" ? "pdf" : "xlsx";
  const mimeType =
    format === "pdf"
      ? "application/pdf"
      : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  const blobUrl = window.URL.createObjectURL(new Blob([response.data], { type: mimeType }));
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = `smartdine_coupon_analytics_${period}.${ext}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => window.URL.revokeObjectURL(blobUrl), 60000);
};

export const fetchRewardConfig = async () => {
  const { data } = await axiosClient.get("/admin/rewards/config/");
  return data;
};

export const updateRewardConfig = async (payload) => {
  const { data } = await axiosClient.put("/admin/rewards/config/", payload);
  return data;
};

export const fetchRewardAnalytics = async ({ period = "all" } = {}) => {
  const { data } = await axiosClient.get("/admin/rewards/analytics/", {
    params: { period },
  });
  return data;
};
