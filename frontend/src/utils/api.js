// src/utils/api.js
// The backend URL comes from VITE_API_URL (see frontend/.env.example).
const BASE_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api').replace(/\/$/, '');

export const clearSession = () => {
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
};

// DRF errors come as {error}, {detail} or {field: [messages]}. Turn any of them into one line.
const errorMessage = (data, status) => {
  if (data?.error) return data.error;
  if (data?.detail) return data.detail;
  if (data && typeof data === 'object') {
    const parts = Object.entries(data).map(([field, messages]) => {
      const text = Array.isArray(messages) ? messages.join(' ') : String(messages);
      return field === 'non_field_errors' ? text : `${field}: ${text}`;
    });
    if (parts.length) return parts.join(' ');
  }
  return `Request failed (HTTP ${status}).`;
};

const request = async (endpoint, init, { auth = true } = {}) => {
  const token = auth ? localStorage.getItem('access_token') : null;
  const headers = { ...init.headers, ...(token && { Authorization: `Bearer ${token}` }) };

  const response = await fetch(`${BASE_URL}${endpoint}`, { ...init, headers });

  // An expired or invalid session: start again at the login page.
  if (response.status === 401 && auth) {
    clearSession();
    window.location.assign('/login');
    throw new Error('Your session has expired. Please log in again.');
  }

  const data = parseJson(await response.text());
  if (!response.ok) throw new Error(errorMessage(data, response.status));
  return data;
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
