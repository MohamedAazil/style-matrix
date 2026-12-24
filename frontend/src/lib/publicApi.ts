import { errorFromResponse } from "@/lib/apiError";

// For pages anyone can open without signing in (share links). Never sends the session token.
const BACKEND_URL = import.meta.env.VITE_BACKEND_URL;

export async function publicJson<T>(path: string, method = "GET", body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  const response = await fetch(`${BACKEND_URL}/api/public${path}`, {
    method,
    headers: { ...(body !== undefined && { "Content-Type": "application/json" }), ...headers },
    ...(body !== undefined && { body: JSON.stringify(body) }),
  });
  if (!response.ok) throw await errorFromResponse(response);
  return response.json();
}

const BROWSER_TOKEN_KEY = "sm-browser-token";

// A random id kept in this browser, e.g. so a visitor can vote in a poll only once
export function getBrowserToken(): string {
  let token = localStorage.getItem(BROWSER_TOKEN_KEY);
  if (!token) {
    token = crypto.randomUUID();
    localStorage.setItem(BROWSER_TOKEN_KEY, token);
  }
  return token;
}
