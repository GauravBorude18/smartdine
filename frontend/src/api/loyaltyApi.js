import axiosClient from "./axiosClient";

export const sendCustomerOtp = async ({ mobile_number, qr_token }) => {
  const { data } = await axiosClient.post("/public/loyalty/send-otp/", {
    mobile_number,
    ...(qr_token ? { qr_token } : {}),
  });
  return data;
};

export const verifyCustomerOtp = async ({ mobile_number, otp, full_name, qr_token }) => {
  const { data } = await axiosClient.post("/public/loyalty/verify-otp/", {
    mobile_number,
    otp,
    ...(full_name ? { full_name } : {}),
    ...(qr_token ? { qr_token } : {}),
  });
  return data;
};

export const fetchCustomerProfile = async (qrToken) => {
  const { data } = await axiosClient.get("/public/loyalty/profile/", {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const updateCustomerProfile = async ({ full_name }) => {
  const { data } = await axiosClient.patch("/public/loyalty/profile/", { full_name });
  return data;
};

export const previewOrderDiscount = async (payload) => {
  const { data } = await axiosClient.post("/public/orders/preview-discount/", payload);
  return data;
};

export const fetchCustomerRewards = async (qrToken) => {
  const { data } = await axiosClient.get("/public/loyalty/rewards/", {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};

export const fetchGuestConversionOffer = async (qrToken) => {
  const { data } = await axiosClient.get("/public/loyalty/conversion-offer/", {
    params: qrToken ? { qr_token: qrToken } : {},
  });
  return data;
};
