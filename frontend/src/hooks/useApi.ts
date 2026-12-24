import { useAppContext } from "@/context/AppContext";
import { errorFromResponse, UPGRADE_EVENT } from "@/lib/apiError";
import { useCallback } from "react";

export function useApi() {
  const { BACKEND_URL, session, logout } = useAppContext();
  const token = session?.access_token;

  // Throws ApiError (with status and FastAPI's detail) for any non-2xx response
  const apiFetch = useCallback(async (path: string, init: RequestInit = {}) => {
    const response = await fetch(`${BACKEND_URL}/api${path}`, {
      ...init,
      headers: { Authorization: `Bearer ${token}`, ...init.headers },
    });

    // The session is no longer valid, so send the user back to login
    if (response.status === 401) await logout();
    if (!response.ok) {
      const error = await errorFromResponse(response);
      if (error.upgrade) window.dispatchEvent(new CustomEvent(UPGRADE_EVENT, { detail: error.upgrade }));
      throw error;
    }
    return response;
  }, [BACKEND_URL, token, logout]);

  const apiJson = useCallback(async <T,>(path: string, method = "GET", body?: unknown): Promise<T> => {
    const response = await apiFetch(path, {
      method,
      ...(body !== undefined && {
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
    });
    return response.json();
  }, [apiFetch]);

  // Multipart upload; the browser sets the boundary header itself
  const apiUpload = useCallback(async <T,>(path: string, form: FormData, method = "POST"): Promise<T> => {
    const response = await apiFetch(path, { method, body: form });
    return response.json();
  }, [apiFetch]);

  return { apiFetch, apiJson, apiUpload, isReady: !!token };
}
