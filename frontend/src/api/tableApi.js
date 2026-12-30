import axiosClient from "./axiosClient";

export const fetchTables = async () => {
  const { data } = await axiosClient.get("/tables/");
  return data.results || data;
};

export const createTable = async (payload) => {
  const { data } = await axiosClient.post("/tables/", payload);
  return data;
};

export const updateTable = async (id, payload) => {
  const { data } = await axiosClient.patch(`/tables/${id}/`, payload);
  return data;
};

export const deactivateTable = async (id) => {
  await axiosClient.delete(`/tables/${id}/`);
};

export const deleteTable = async (id) => {
  await axiosClient.delete(`/tables/${id}/?hard=true`);
};

export const regenerateTableQR = async (id) => {
  const { data } = await axiosClient.post(`/tables/${id}/regenerate-qr/`);
  return data;
};

export const downloadTableQRBlob = async (id) => {
  const response = await axiosClient.get(`/tables/${id}/qr-download/`, {
    responseType: "blob",
  });
  return response.data;
};
