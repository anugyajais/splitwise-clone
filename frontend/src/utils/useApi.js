import { useCallback, useEffect, useState } from 'react';
import { apiCall } from './api';

// Load JSON from the API. Returns { data, error, status, loading, reload };
// status is the HTTP status of a failed request.
// Pass null as the path to load nothing.
export function useApi(path) {
  const [version, setVersion] = useState(0);
  const key = path ? `${path}#${version}` : null;
  const [state, setState] = useState({ key: null, path: null, data: null, error: null, status: null });

  useEffect(() => {
    if (!key) return undefined;
    let cancelled = false;
    apiCall(path).then(
      (data) => !cancelled && setState({ key, path, data, error: null, status: null }),
      (error) => !cancelled && setState({ key, path, data: null, error: error.message, status: error.status ?? null }),
    );
    return () => {
      cancelled = true;
    };
  }, [key, path]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const samePath = state.path === path;
  return {
    // Keep showing the previous data for the same path while it reloads.
    data: samePath ? state.data : null,
    error: state.key === key ? state.error : null,
    status: state.key === key ? state.status : null,
    loading: Boolean(key) && state.key !== key,
    reload,
  };
}
