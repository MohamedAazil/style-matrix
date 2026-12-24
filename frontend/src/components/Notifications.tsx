import { CardSkeleton, LoadError } from "@/components/daily/LoadError";
import { Button } from "@/components/ui/button";
import { FeatureDemoBadge } from "@/components/ui/feature-states";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { useApiDelete } from "@/lib/daily/api";
import { localDateKey, relativeTime } from "@/lib/daily/format";
import type { InboxNotification, InboxResponse } from "@/lib/daily/types";
import { useResource } from "@/lib/daily/useResource";
import { cn } from "@/lib/utils";
import {
  Bell, BellOff, CalendarClock, CheckCheck, MessageSquareText, Settings2, Shirt, Trash2, Vote, type LucideIcon,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

const KIND_ICONS: Record<string, LucideIcon> = {
  morning_outfit: Shirt,
  event_reminder: CalendarClock,
  poll_result: Vote,
  stylist_reply: MessageSquareText,
};

function NotificationRow({ notification, onOpen, onDelete }: {
  notification: InboxNotification;
  onOpen: (notification: InboxNotification) => void;
  onDelete: (notification: InboxNotification) => void;
}) {
  const Icon = KIND_ICONS[notification.kind] ?? Bell;
  const unread = !notification.read_at;
  const images = (notification.data?.image_urls ?? []).filter((url): url is string => typeof url === "string").slice(0, 4);

  return (
    <li className={cn("group relative flex gap-3 rounded-2xl border p-3 sm:p-4 transition-colors", unread ? "bg-card" : "bg-card/50")}>
      <button
        type="button"
        onClick={() => onOpen(notification)}
        className="absolute inset-0 rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        aria-label={`${unread ? "Unread: " : ""}${notification.title}`}
      />
      <span className={cn(
        "relative grid size-10 shrink-0 place-items-center rounded-full",
        unread ? "bg-indigo-500/20 text-brand-soft" : "bg-muted text-muted-foreground",
      )}>
        <Icon className="size-5" />
        {unread && <span className="absolute -right-0.5 -top-0.5 size-2.5 rounded-full bg-rose-500 ring-2 ring-card" aria-hidden="true" />}
      </span>
      <div className="min-w-0 grow pointer-events-none">
        <div className="flex items-baseline justify-between gap-3">
          <p className={cn("text-sm truncate", unread ? "font-semibold" : "font-medium text-foreground/80")}>{notification.title}</p>
          <time dateTime={notification.created_at} className="shrink-0 text-xs text-muted-foreground">
            {relativeTime(notification.created_at)}
          </time>
        </div>
        {notification.body && <p className="mt-0.5 text-sm text-muted-foreground line-clamp-2">{notification.body}</p>}
        {images.length > 0 && (
          <div className="mt-2 flex gap-1.5">
            {images.map((url) => (
              <img key={url} src={url} alt="" loading="lazy" className="size-12 rounded-lg bg-tile object-contain" />
            ))}
          </div>
        )}
      </div>
      <Button
        size="icon-sm"
        variant="ghost"
        onClick={() => onDelete(notification)}
        aria-label={`Delete "${notification.title}"`}
        className="relative z-10 self-start text-muted-foreground opacity-100 sm:opacity-0 sm:group-hover:opacity-100 focus-visible:opacity-100"
      >
        <Trash2 />
      </Button>
    </li>
  );
}

export default function Notifications() {
  const inbox = useResource<InboxResponse>("/daily/notifications?limit=50");
  const { apiJson } = useApi();
  const apiDelete = useApiDelete();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const markRead = (id: number) => {
    const now = new Date().toISOString();
    inbox.setData((current) => ({
      unread: Math.max(0, current.unread - (current.items.some((item) => item.id === id && !item.read_at) ? 1 : 0)),
      items: current.items.map((item) => (item.id === id && !item.read_at ? { ...item, read_at: now } : item)),
    }));
  };

  const open = async (notification: InboxNotification) => {
    if (!notification.read_at) {
      markRead(notification.id);
      apiJson(`/daily/notifications/${notification.id}/read`, "POST").catch((error) => console.error(error));
    }
    const url = notification.data?.url;
    if (typeof url === "string" && url.startsWith("/")) navigate(url);
  };

  const markAllRead = async () => {
    const snapshot = inbox.data;
    const now = new Date().toISOString();
    inbox.setData((current) => ({ unread: 0, items: current.items.map((item) => ({ ...item, read_at: item.read_at ?? now })) }));
    try {
      await apiJson("/daily/notifications/read-all", "POST");
    } catch (error) {
      if (snapshot) inbox.setData(() => snapshot);
      showToast(errorMessage(error, "Couldn't mark everything read."), { isError: true });
    }
  };

  const remove = async (notification: InboxNotification) => {
    const snapshot = inbox.data;
    inbox.setData((current) => ({
      unread: current.unread - (notification.read_at ? 0 : 1),
      items: current.items.filter((item) => item.id !== notification.id),
    }));
    try {
      await apiDelete(`/daily/notifications/${notification.id}`);
    } catch (error) {
      if (snapshot) inbox.setData(() => snapshot);
      showToast(errorMessage(error, "Couldn't delete that notification."), { isError: true });
    }
  };

  const data = inbox.data;
  const todayKey = localDateKey(new Date());
  const groups = data
    ? [
        { label: "Today", items: data.items.filter((item) => localDateKey(new Date(item.created_at)) === todayKey) },
        { label: "Earlier", items: data.items.filter((item) => localDateKey(new Date(item.created_at)) !== todayKey) },
      ].filter((group) => group.items.length > 0)
    : [];

  return (
    <div className="max-w-2xl pb-8">
      <PageHeader title="Inbox" description={data && data.unread > 0 ? `${data.unread} unread` : "Morning outfits and updates sent to you."}>
        <div className="flex flex-wrap items-center gap-2">
          <FeatureDemoBadge feature="daily_push" />
          <Button size="sm" variant="ghost" asChild>
            <Link to="/settings#notifications"><Settings2 /> Settings</Link>
          </Button>
          <Button size="sm" variant="secondary" onClick={markAllRead} disabled={!data || data.unread === 0}>
            <CheckCheck /> Mark all read
          </Button>
        </div>
      </PageHeader>

      {inbox.error ? (
        <LoadError icon={Bell} title="Couldn't load your inbox" error={inbox.error} onRetry={inbox.retry} />
      ) : inbox.loading || !data ? (
        <CardSkeleton rows={4} className="h-20" />
      ) : data.items.length === 0 ? (
        <EmptyState icon={BellOff} title="You're all caught up" description="Morning outfits, event reminders and replies will show up here.">
          <Button variant="secondary" asChild><Link to="/settings#notifications">Set up morning outfits</Link></Button>
        </EmptyState>
      ) : (
        <div className="space-y-6">
          {groups.map((group) => (
            <section key={group.label} aria-label={group.label}>
              <h3 className="mb-2 px-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{group.label}</h3>
              <ul className="space-y-2">
                {group.items.map((notification) => (
                  <NotificationRow key={notification.id} notification={notification} onOpen={open} onDelete={remove} />
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
