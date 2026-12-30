import { createContext, useContext, useEffect, useState } from "react";
import { fetchCurrentUser, loginStaff, logoutStaff } from "../api/authApi";
import { clearStoredAuth, getStoredToken } from "../api/axiosClient";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    const token = getStoredToken("smartdine_access_token");
    const saved = localStorage.getItem("smartdine_user");
    if (!token || !saved) {
      return null;
    }
    try {
      return JSON.parse(saved);
    } catch (_err) {
      return null;
    }
  });
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const handleAuthExpired = () => {
      clearStoredAuth();
      setUser(null);
    };
    window.addEventListener("smartdine:auth-expired", handleAuthExpired);
    return () => window.removeEventListener("smartdine:auth-expired", handleAuthExpired);
  }, []);

  useEffect(() => {
    const verifySession = async () => {
      const token = getStoredToken("smartdine_access_token");
      const refresh = getStoredToken("smartdine_refresh_token");
      if (!token && !refresh) {
        clearStoredAuth();
        setUser(null);
        setLoading(false);
        return;
      }
      try {
        const profile = await fetchCurrentUser();
        setUser(profile);
        localStorage.setItem("smartdine_user", JSON.stringify(profile));
      } catch (_err) {
        clearStoredAuth();
        setUser(null);
      } finally {
        setLoading(false);
      }
    };
    verifySession();
  }, []);

  const login = async (credentials) => {
    const data = await loginStaff(credentials);
    localStorage.setItem("smartdine_access_token", data.access);
    localStorage.setItem("smartdine_refresh_token", data.refresh);
    localStorage.setItem("smartdine_user", JSON.stringify(data.user));
    setUser(data.user);
    return data.user;
  };

  const logout = async () => {
    const refresh = getStoredToken("smartdine_refresh_token");
    try {
      if (refresh) {
        await logoutStaff(refresh);
      }
    } catch (_err) {
      // Ignore blacklist failure if token is already expired.
    } finally {
      clearStoredAuth();
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside an AuthProvider");
  }
  return ctx;
}
