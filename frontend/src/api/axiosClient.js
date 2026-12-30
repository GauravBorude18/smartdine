import axios from "axios";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api/v1";

export function getStoredToken(key) {
  const val = localStorage.getItem(key);
  if (!val || val === "undefined" || val === "null") {
    return null;
  }
  return val;
}

export function clearStoredAuth() {
  localStorage.removeItem("smartdine_access_token");
  localStorage.removeItem("smartdine_refresh_token");
  localStorage.removeItem("smartdine_user");
}

function setHeader(headers, name, value) {
  if (!headers) return;
  if (typeof headers.set === "function") {
    headers.set(name, value);
  } else {
    headers[name] = value;
  }
}

function deleteHeader(headers, name) {
  if (!headers) return;
  if (typeof headers.delete === "function") {
    headers.delete(name);
  } else {
    delete headers[name];
  }
}

const axiosClient = axios.create({
  baseURL: API_BASE_URL,
});

axiosClient.interceptors.request.use((config) => {
  const url = config.url || "";
  const isAuthPublicEndpoint =
    url.includes("/auth/login/") ||
    url.includes("/auth/refresh/") ||
    url.startsWith("/public/");

  const accessToken = getStoredToken("smartdine_access_token");
  if (accessToken && !isAuthPublicEndpoint) {
    setHeader(config.headers, "Authorization", `Bearer ${accessToken}`);
  }

  const guestToken = getStoredToken("smartdine_guest_session");
  if (guestToken) {
    setHeader(config.headers, "X-Guest-Session", guestToken);
  }

  const loyaltyToken = getStoredToken("smartdine_loyalty_session");
  if (loyaltyToken) {
    setHeader(config.headers, "X-Loyalty-Session", loyaltyToken);
  }

  // Let the browser generate multipart/form-data with its boundary for FormData uploads.
  if (config.data instanceof FormData) {
    deleteHeader(config.headers, "Content-Type");
  } else if (config.data !== undefined && !config.headers?.["Content-Type"]) {
    setHeader(config.headers, "Content-Type", "application/json");
  }

  return config;
});

axiosClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const reqUrl = originalRequest?.url || "";
    const isPublicEndpoint = reqUrl.startsWith("/public/");

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !isPublicEndpoint &&
      !reqUrl.includes("/auth/login/") &&
      !reqUrl.includes("/auth/refresh/")
    ) {
      originalRequest._retry = true;
      const refreshToken = getStoredToken("smartdine_refresh_token");
      if (refreshToken) {
        try {
          const res = await axios.post(`${API_BASE_URL}/auth/refresh/`, {
            refresh: refreshToken,
          });
          localStorage.setItem("smartdine_access_token", res.data.access);
          if (res.data.refresh) {
            localStorage.setItem("smartdine_refresh_token", res.data.refresh);
          }
          setHeader(originalRequest.headers, "Authorization", `Bearer ${res.data.access}`);
          return axiosClient(originalRequest);
        } catch (_refreshError) {
          clearStoredAuth();
          window.dispatchEvent(new Event("smartdine:auth-expired"));
        }
      } else {
        clearStoredAuth();
        window.dispatchEvent(new Event("smartdine:auth-expired"));
      }
    }
    return Promise.reject(error);
  }
);

export default axiosClient;
