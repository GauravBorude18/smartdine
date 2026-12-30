import axiosClient from "./axiosClient";

export const loginStaff = async (credentials) => {
  const { data } = await axiosClient.post("/auth/login/", credentials);
  return data;
};

export const logoutStaff = async (refresh) => {
  const { data } = await axiosClient.post("/auth/logout/", { refresh });
  return data;
};

export const fetchCurrentUser = async () => {
  const { data } = await axiosClient.get("/auth/me/");
  return data;
};

export const fetchStaffList = async () => {
  const { data } = await axiosClient.get("/staff/");
  return data;
};

export const createStaffMember = async (payload) => {
  const { data } = await axiosClient.post("/staff/", payload);
  return data;
};

export const updateStaffMember = async (staffId, payload) => {
  const { data } = await axiosClient.patch(`/staff/${staffId}/`, payload);
  return data;
};
