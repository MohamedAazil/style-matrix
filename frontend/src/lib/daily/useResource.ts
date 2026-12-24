import { useApi } from "@/hooks/useApi";
import { useCallback, useEffect, useState } from "react";

interface ResourceState<T> {
  path: string | null;
  data: T | null;
  error: unknown;
}

// GETs a signed-in endpoint and keeps the result; data is null while the current path loads
export function useResource<T>(path: string | null) {
  const { apiJson, isReady } = useApi();
  const [state, setState] = useState<ResourceState<T>>({ path: null, data: null, error: null });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (!isReady || !path) return;
    let isCurrent = true;
    apiJson<T>(path)
      .then((data) => {
        if (isCurrent) setState({ path, data, error: null });
      })
      .catch((error) => {
        console.error(error);
        if (isCurrent) setState({ path, data: null, error });
      });
    return () => {
      isCurrent = false;
    };
  }, [path, isReady, apiJson, version]);

  const reload = useCallback(() => setVersion((current) => current + 1), []);

  // Retry after an error shows the loading state again
  const retry = useCallback(() => {
    setState((current) => ({ ...current, path: null, error: null }));
    setVersion((current) => current + 1);
  }, []);

  const setData = useCallback((update: (current: T) => T) => {
    setState((current) => (current.data === null ? current : { ...current, data: update(current.data) }));
  }, []);

  const isCurrentPath = state.path === path;
  return {
    data: isCurrentPath ? state.data : null,
    error: isCurrentPath ? state.error : null,
    loading: !isCurrentPath || (state.data === null && !state.error),
    reload,
    retry,
    setData,
  };
}
