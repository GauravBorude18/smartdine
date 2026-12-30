import axiosClient from "./axiosClient";

export const fetchCategories = async () => {
  const { data } = await axiosClient.get("/menu/categories/");
  return data.results || data;
};

export const createCategory = async (payload) => {
  const { data } = await axiosClient.post("/menu/categories/", payload);
  return data;
};

export const updateCategory = async (id, payload) => {
  const { data } = await axiosClient.patch(`/menu/categories/${id}/`, payload);
  return data;
};

export const deleteCategory = async (id) => {
  await axiosClient.delete(`/menu/categories/${id}/`);
};

export const fetchMenuItems = async (params = {}) => {
  const { data } = await axiosClient.get("/menu/items/", { params });
  return data.results || data;
};

export const createMenuItem = async (formData) => {
  const { data } = await axiosClient.post("/menu/items/", formData);
  return data;
};

export const updateMenuItem = async (id, formData) => {
  const { data } = await axiosClient.patch(`/menu/items/${id}/`, formData);
  return data;
};

export const deleteMenuItem = async (id) => {
  await axiosClient.delete(`/menu/items/${id}/`);
};

export const toggleMenuItemAvailability = async (id, isAvailable) => {
  const { data } = await axiosClient.patch(`/menu/items/${id}/availability/`, {
    is_available: isAvailable,
  });
  return data;
};
