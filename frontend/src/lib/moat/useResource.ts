import { useApi } from "@/hooks/useApi";
import { useCallback, useEffect, useState } from "react";

// Loads a signed-in JSON resource and exposes reload/setData for optimistic updates
export function useResource<T>(path: string | null) {
  const { apiJson, isReady } = useApi();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (!isReady || !path) return;
    let isCurrent = true;
    apiJson<T>(path)
      .then((response) => {
        if (!isCurrent) return;
        setData(response);
        setError(null);
      })
      .catch((caught) => {
        console.error(caught);
        if (isCurrent) setError(caught);
      });
    return () => {
      isCurrent = false;
    };
  }, [apiJson, isReady, path, version]);

  const reload = useCallback(() => setVersion((current) => current + 1), []);
  return { data, setData, error, reload, loading: data === null && error === null };
}
