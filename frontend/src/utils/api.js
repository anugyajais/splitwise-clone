// The backend URL comes from VITE_API_URL (see frontend/.env.example).
const BASE_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api').replace(/\/$/, '');

const ACCESS = 'access_token';
const REFRESH = 'refresh_token';

export const session = {
  get access() {
    return localStorage.getItem(ACCESS);
  },
  get refresh() {
    return localStorage.getItem(REFRESH);
  },
  save({ access, refresh }) {
    if (access) localStorage.setItem(ACCESS, access);
    if (refresh) localStorage.setItem(REFRESH, refresh);
  },
  clear() {
    localStorage.removeItem(ACCESS);
    localStorage.removeItem(REFRESH);
  },
  isLoggedIn() {
    return Boolean(localStorage.getItem(REFRESH) || localStorage.getItem(ACCESS));
  },
};

export class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

const FIELD_LABELS = {
  paid_by: 'Payer',
  splits: 'Split',
  fx_rate: 'Exchange rate',
  to_user: 'Paid to',
  from_user: 'Paid by',
  detail: '',
  non_field_errors: '',
};

// DRF errors come as {detail}, {field: [messages]} or a list. Turn any of them into one line.
const errorMessage = (data, status) => {
  if (typeof data === 'string') return data;
  if (Array.isArray(data)) return data.join(' ');
  if (data && typeof data === 'object') {
    const parts = Object.entries(data)
      .filter(([field]) => field !== 'errors')
      .map(([field, messages]) => {
        const text = Array.isArray(messages) ? messages.join(' ') : String(messages);
        const label = field in FIELD_LABELS ? FIELD_LABELS[field] : field.replace(/_/g, ' ');
        return label ? `${label[0].toUpperCase()}${label.slice(1)}: ${text}` : text;
      });
    if (parts.length) return parts.join(' ');
  }
  if (status >= 500) return 'Something went wrong on the server. Please try again.';
  return `Request failed (HTTP ${status}).`;
};

// Empty bodies (204) give null; non-JSON bodies (e.g. a proxy's HTML error page) give null too.
const parseJson = (text) => {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
};

// One refresh at a time, shared by every request that hit a 401 meanwhile (D17).
let refreshing = null;
const refreshAccess = () => {
  if (!refreshing) {
    refreshing = (async () => {
      const refresh = session.refresh;
      if (!refresh) return false;
      try {
        const response = await fetch(`${BASE_URL}/auth/refresh/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh }),
        });
        if (!response.ok) return false;
        session.save(await response.json());
        return true;
      } catch {
        return false;
      }
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
};

const goToLogin = () => {
  session.clear();
  const here = window.location.pathname + window.location.search;
  if (!window.location.pathname.startsWith('/login')) {
    window.location.assign(`/login?next=${encodeURIComponent(here)}`);
  }
};

const request = async (endpoint, init, { auth = true, retried = false } = {}) => {
  const token = auth ? session.access : null;
  const headers = { ...init.headers, ...(token && { Authorization: `Bearer ${token}` }) };

  let response;
  try {
    response = await fetch(`${BASE_URL}${endpoint}`, { ...init, headers });
  } catch {
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0, null);
  }

  // The access token lasts 15 minutes: refresh it once, then retry the request.
  if (response.status === 401 && auth) {
    if (!retried && (await refreshAccess())) {
      return request(endpoint, init, { auth, retried: true });
    }
    goToLogin();
    throw new ApiError('Your session has expired. Please log in again.', 401, null);
  }

  const data = parseJson(await response.text());
  if (!response.ok) throw new ApiError(errorMessage(data, response.status), response.status, data);
  return data;
};

export const apiCall = (endpoint, method = 'GET', body = null, options = {}) =>
  request(
    endpoint,
    {
      method,
      headers: { 'Content-Type': 'application/json' },
      ...(body && { body: JSON.stringify(body) }),
    },
    options,
  );

export const apiUpload = (endpoint, file) => {
  const formData = new FormData();
  formData.append('file', file);
  // No Content-Type header: the browser sets multipart/form-data with the right boundary.
  return request(endpoint, { method: 'POST', body: formData });
};

export const login = async (username, password) => {
  // auth: false, so a 401 here means "wrong password" rather than an expired session
  const tokens = await apiCall('/auth/login/', 'POST', { username, password }, { auth: false });
  session.save(tokens);
};

export const signup = async (details) => {
  const data = await apiCall('/auth/signup/', 'POST', details, { auth: false });
  session.save(data);
  return data.user;
};

export const logout = async () => {
  const refresh = session.refresh;
  session.clear();
  if (refresh) {
    // Best effort: blacklist the refresh token so it can't be reused.
    await apiCall('/auth/logout/', 'POST', { refresh }, { auth: false }).catch(() => {});
  }
};
