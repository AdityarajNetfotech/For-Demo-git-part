import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/auth/AuthContext";

const HospitalContext = createContext({ hospitals: [], current: null, setCurrent: () => {} });

export function HospitalProvider({ children }) {
  const { user } = useAuth();
  const [hospitals, setHospitals] = useState([]);
  const [current, setCurrent] = useState(null);

  useEffect(() => {
    if (!user || !["super_admin", "hospital_admin"].includes(user.role)) {
      setHospitals([]);
      setCurrent(null);
      // for non-admin roles: still set their assigned hospital_id from user object
      if (user && user.hospital_id) {
        localStorage.setItem("hms_hospital_id", user.hospital_id);
      }
      return;
    }
    api.get("/hospitals").then((r) => {
      setHospitals(r.data);
      const saved = localStorage.getItem("hms_hospital_id");
      const found = r.data.find((h) => h.id === saved) || r.data[0];
      setCurrent(found);
      localStorage.setItem("hms_hospital_id", found.id);
    }).catch(() => {});
  }, [user]);

  const update = (h) => {
    setCurrent(h);
    localStorage.setItem("hms_hospital_id", h.id);
    // broadcast so all pages can re-fetch
    window.dispatchEvent(new CustomEvent("hms:hospital-changed", { detail: h }));
  };

  return (
    <HospitalContext.Provider value={{ hospitals, current, setCurrent: update }}>
      {children}
    </HospitalContext.Provider>
  );
}

export const useHospital = () => useContext(HospitalContext);
