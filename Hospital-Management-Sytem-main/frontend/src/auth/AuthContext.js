import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const t = localStorage.getItem("hms_token");
    if (!t) { setUser(false); setLoading(false); return; }
    (async () => {
      try {
        const { data } = await api.get("/auth/me");
        setUser(data);
      } catch {
        localStorage.removeItem("hms_token");
        setUser(false);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const login = async (username, password) => {
    const { data } = await api.post("/auth/login", { username, password });
    if (data.access_token) localStorage.setItem("hms_token", data.access_token);
    setUser(data.user);
    return data.user;
  };

  /** Persist a token obtained out-of-band (e.g. SSO one-time code exchange)
   *  and hydrate the user via /auth/me. Returns the user record. */
  const setSession = async (accessToken) => {
    localStorage.setItem("hms_token", accessToken);
    const { data: me } = await api.get("/auth/me");
    setUser(me);
    return me;
  };

  const logout = async () => {
    try { await api.post("/auth/logout"); } catch {}
    localStorage.removeItem("hms_token");
    setUser(false);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, setSession }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
