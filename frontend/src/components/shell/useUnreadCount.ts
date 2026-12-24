import { useApi } from "@/hooks/useApi";
import type { InboxResponse } from "@/lib/daily/types";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

const REFRESH_MS = 90_000;

// Unread inbox count for the bell. Refreshes on navigation (so leaving the inbox
// clears it), when the tab regains focus, and every 90 seconds.
export function useUnreadCount(enabled: boolean) {
  const { apiJson, isReady } = useApi();
  const { pathname } = useLocation();
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    if (!enabled || !isReady) return;
    let isCurrent = true;
    const load = () => {
      apiJson<InboxResponse>("/daily/notifications?limit=1")
        .then((data) => {
          if (isCurrent) setUnread(data.unread);
        })
        .catch(() => undefined);
    };
    load();
    const timer = window.setInterval(load, REFRESH_MS);
    const onFocus = () => {
      if (document.visibilityState === "visible") load();
    };
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      isCurrent = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [enabled, isReady, apiJson, pathname]);

  return enabled ? unread : 0;
}
