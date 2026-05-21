import axios from "axios";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
export const API = `${BACKEND_URL}/api`;

export const api = axios.create({
  baseURL: API,
});

// Attach Bearer token + active hospital_id on every request
api.interceptors.request.use((config) => {
  const t = localStorage.getItem("hms_token");
  if (t) config.headers.Authorization = `Bearer ${t}`;
  const h = localStorage.getItem("hms_hospital_id");
  if (h) config.headers["X-Hospital-Id"] = h;
  return config;
});

// Silently swallow 401 from background fetches (after logout / token expiry).
// Auth endpoints still surface errors to the caller via Promise rejection;
// here we just convert "user is not logged in" into a no-op to avoid the
// red runtime-error overlay during logout transitions.
api.interceptors.response.use(
  (resp) => resp,
  (err) => {
    if (err?.response?.status === 401 && !localStorage.getItem("hms_token")) {
      return Promise.resolve({ data: null, status: 401, silentlyHandled: true });
    }
    return Promise.reject(err);
  }
);

export default api;
