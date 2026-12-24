import PlanBadge from "@/components/PlanBadge";
import CommandPalette from "@/components/shell/CommandPalette";
import { useUnreadCount } from "@/components/shell/useUnreadCount";
import UpgradeModal from "@/components/UpgradeModal";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { PageLoading } from "@/components/ui/page-states";
import { useAppContext } from "@/context/AppContext";
import { isFeatureEnabled, useFeatures, type FeaturesResponse } from "@/lib/features";
import {
  ACCOUNT_ITEMS, NAV_SECTIONS, pageTitle, PRIMARY_MOBILE_PATHS, type NavItem, type NavSection,
} from "@/lib/navigation";
import { useColorScheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { motion } from "framer-motion";
import { Bell, Ellipsis, LogOut, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun } from "lucide-react";
import { Suspense, useEffect, useState, type CSSProperties } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

const COLLAPSED_KEY = "sm-sidebar-collapsed";

const isVisible = (data: FeaturesResponse | null) => (item: NavItem) => !item.feature || isFeatureEnabled(data, item.feature);

const visibleSections = (data: FeaturesResponse | null): NavSection[] =>
  NAV_SECTIONS.map((section) => ({ ...section, items: section.items.filter(isVisible(data)) }))
    .filter((section) => section.items.length > 0);

function readCollapsed() {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

export default function Dashboard() {
  const { pathname } = useLocation();
  const { data } = useFeatures();
  const sections = visibleSections(data);
  const account = ACCOUNT_ITEMS.filter(isVisible(data));
  const inboxOn = isFeatureEnabled(data, "daily_push");
  const unread = useUnreadCount(inboxOn);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const title = pageTitle(pathname);

  const toggleCollapsed = () => {
    setCollapsed((current) => {
      try {
        localStorage.setItem(COLLAPSED_KEY, current ? "0" : "1");
      } catch {
        // Not saved: fine for this visit
      }
      return !current;
    });
  };

  // Ctrl/Cmd+K opens the command palette from anywhere
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    document.title = title === "Style Matrix" ? title : `${title} · Style Matrix`;
  }, [title]);

  const allPages = [...sections.flatMap((section) => section.items), ...account];

  return (
    <div
      className="min-h-dvh bg-background text-foreground"
      style={{ "--sidebar-w": collapsed ? "4.75rem" : "16.5rem" } as CSSProperties}
    >
      <div className="app-backdrop pointer-events-none fixed inset-0 z-0" aria-hidden="true" />

      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-primary-foreground"
      >
        Skip to content
      </a>

      <Sidebar sections={sections} account={account} collapsed={collapsed} onToggle={toggleCollapsed} unread={unread} />
      <BottomNav sections={sections} account={account} unread={unread} />
      <UpgradeModal />
      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        pages={allPages}
        chatEnabled={isFeatureEnabled(data, "chat_stylist")}
      />

      <div className="relative z-10 md:pl-(--sidebar-w) transition-[padding] duration-200">
        <TopBar title={title} unread={unread} inboxOn={inboxOn} onSearch={() => setPaletteOpen(true)} />
        <main id="main" tabIndex={-1} className="px-4 pt-5 pb-24 sm:px-6 md:px-8 md:pt-6 md:pb-12 outline-none">
          <motion.div
            key={pathname}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2, ease: "easeOut" }}
            className="mx-auto w-full max-w-6xl"
          >
            <Suspense fallback={<PageLoading />}>
              <Outlet />
            </Suspense>
          </motion.div>
        </main>
      </div>
    </div>
  );
}

// --- Top bar ------------------------------------------------------------------

function ThemeToggle({ className }: { className?: string }) {
  const { resolved, toggle } = useColorScheme();
  const label = resolved === "dark" ? "Switch to light theme" : "Switch to dark theme";
  return (
    <button type="button" onClick={toggle} aria-label={label} title={label} className={cn(iconButton, className)}>
      {resolved === "dark" ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}
    </button>
  );
}

const iconButton =
  "relative grid size-9 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground";

function BellLink({ unread }: { unread: number }) {
  const label = unread > 0 ? `Inbox, ${unread} unread` : "Inbox";
  return (
    <Link to="/notifications" aria-label={label} title={label} className={iconButton}>
      <Bell className="size-[18px]" />
      {unread > 0 && (
        <span className="absolute right-1 top-1 grid min-w-4 h-4 place-items-center rounded-full bg-rose-500 px-1 text-[10px] font-bold leading-none text-white ring-2 ring-background tabular-nums">
          {unread > 9 ? "9+" : unread}
        </span>
      )}
    </Link>
  );
}

function TopBar({ title, unread, inboxOn, onSearch }: { title: string; unread: number; inboxOn: boolean; onSearch: () => void }) {
  return (
    <header className="sticky top-0 z-30 border-b border-border/60 bg-background/75 backdrop-blur-xl">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4 sm:px-6 md:h-16 md:px-8">
        <Link to="/today" className="flex items-center gap-2 md:hidden" aria-label="Style Matrix home">
          <Logo />
        </Link>
        <h1 className="hidden truncate text-sm font-medium text-muted-foreground md:block">{title}</h1>

        <div className="ml-auto flex items-center gap-1.5">
          <button
            type="button"
            onClick={onSearch}
            className="hidden h-9 w-64 items-center gap-2 rounded-lg border bg-card/70 px-3 text-sm text-muted-foreground shadow-xs transition-colors hover:bg-accent hover:text-foreground sm:flex lg:w-72"
          >
            <Search className="size-4" />
            <span className="grow text-left">Search or jump to...</span>
            <kbd className="rounded border bg-muted px-1.5 py-0.5 text-[10px] font-medium">{isMac ? "⌘" : "Ctrl"} K</kbd>
          </button>
          <button type="button" onClick={onSearch} aria-label="Search" className={cn(iconButton, "sm:hidden")}>
            <Search className="size-[18px]" />
          </button>
          <ThemeToggle />
          {inboxOn && <BellLink unread={unread} />}
        </div>
      </div>
    </header>
  );
}

function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <img src="/icon.svg" alt="" width={28} height={28} className="size-7 rounded-lg shadow-sm" />
      {!compact && <span className="text-base font-semibold tracking-tight">Style Matrix</span>}
    </span>
  );
}

// --- Sidebar, for larger screens ------------------------------------------------

function SidebarLink({ item, collapsed, onNavigate, badge }: { item: NavItem; collapsed?: boolean; onNavigate?: () => void; badge?: number }) {
  return (
    <NavLink
      to={item.path}
      onClick={onNavigate}
      title={collapsed ? item.name : undefined}
      aria-label={collapsed ? item.name : undefined}
      className={({ isActive }) =>
        cn(
          "group relative flex items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors",
          collapsed && "justify-center px-0",
          isActive
            ? "bg-primary/10 text-foreground"
            : "text-muted-foreground hover:bg-accent/70 hover:text-foreground",
        )
      }
    >
      {({ isActive }) => (
        <>
          {isActive && <span className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-primary" aria-hidden="true" />}
          <item.icon className={cn("size-[18px] shrink-0", isActive && "text-brand")} />
          {!collapsed && <span className="truncate">{item.name}</span>}
          {!!badge && badge > 0 && (
            <span className={cn(
              "rounded-full bg-rose-500 text-[10px] font-bold text-white tabular-nums",
              collapsed ? "absolute right-2 top-1 size-2" : "ml-auto px-1.5 py-0.5",
            )}>
              {!collapsed && (badge > 9 ? "9+" : badge)}
            </span>
          )}
        </>
      )}
    </NavLink>
  );
}

function SectionList({ sections, collapsed, onNavigate }: { sections: NavSection[]; collapsed?: boolean; onNavigate?: () => void }) {
  return (
    <div className="space-y-5">
      {sections.map((section) => (
        <div key={section.title ?? "main"}>
          {section.title && (collapsed ? (
            <div className="mx-3 mb-2 border-t" aria-hidden="true" />
          ) : (
            <p className="px-2.5 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground/80">
              {section.title}
            </p>
          ))}
          <ul className="space-y-0.5">
            {section.items.map((item) => (
              <li key={item.path}>
                <SidebarLink item={item} collapsed={collapsed} onNavigate={onNavigate} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Sidebar({ sections, account, collapsed, onToggle, unread }: {
  sections: NavSection[];
  account: NavItem[];
  collapsed: boolean;
  onToggle: () => void;
  unread: number;
}) {
  const { user, logout } = useAppContext();
  const initial = (user?.email ?? "?").charAt(0).toUpperCase();

  return (
    <aside
      aria-label="Sidebar"
      className="hidden md:flex fixed inset-y-0 left-0 z-40 w-(--sidebar-w) flex-col border-r bg-sidebar backdrop-blur-xl transition-[width] duration-200"
    >
      <div className={cn("flex h-16 items-center gap-2 px-4", collapsed && "justify-center px-0")}>
        <Link to="/today" aria-label="Style Matrix home" className="rounded-lg">
          <Logo compact={collapsed} />
        </Link>
      </div>

      <nav aria-label="Main" className={cn("grow overflow-y-auto px-3 pb-4 pt-2 [scrollbar-width:thin]", collapsed && "px-2")}>
        <SectionList sections={sections} collapsed={collapsed} />
      </nav>

      <div className={cn("border-t px-3 py-3 space-y-0.5", collapsed && "px-2")}>
        {account.map((item) => (
          <SidebarLink key={item.path} item={item} collapsed={collapsed} badge={item.path === "/notifications" ? unread : undefined} />
        ))}
        <button
          type="button"
          onClick={onToggle}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed}
          className={cn(
            "flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-accent/70 hover:text-foreground",
            collapsed && "justify-center px-0",
          )}
        >
          {collapsed ? <PanelLeftOpen className="size-[18px]" /> : <PanelLeftClose className="size-[18px]" />}
          {!collapsed && <span>Collapse</span>}
        </button>
      </div>

      <div className={cn("flex items-center gap-3 border-t px-4 py-3", collapsed && "flex-col px-2")}>
        <div
          className="grid size-9 shrink-0 place-items-center rounded-full bg-linear-to-br from-indigo-500 to-rose-500 text-sm font-semibold text-white"
          title={user?.email ?? undefined}
          aria-hidden="true"
        >
          {initial}
        </div>
        {!collapsed && (
          <div className="min-w-0 grow">
            <p className="text-sm font-medium truncate">{user?.email || "..."}</p>
            <PlanBadge className="mt-0.5" />
          </div>
        )}
        <button type="button" onClick={logout} aria-label="Sign out" title="Sign out" className={cn(iconButton, "size-8 shrink-0")}>
          <LogOut className="size-4" />
        </button>
      </div>
    </aside>
  );
}

// --- Bottom navigation and More sheet, for phones --------------------------------

const bottomLinkClass = (isActive: boolean) =>
  cn(
    "relative flex w-full flex-col items-center gap-1 pt-2 pb-1.5 text-[11px] font-medium transition-colors",
    isActive ? "text-brand" : "text-muted-foreground",
  );

function BottomNav({ sections, account, unread }: { sections: NavSection[]; account: NavItem[]; unread: number }) {
  const [moreOpen, setMoreOpen] = useState(false);
  const { pathname } = useLocation();
  const { logout } = useAppContext();
  const allItems = sections.flatMap((section) => section.items);
  const primary = PRIMARY_MOBILE_PATHS.flatMap((path) => allItems.filter((item) => item.path === path));
  const moreActive = !primary.some((item) => pathname.startsWith(item.path));
  const rest = sections
    .map((section) => ({ ...section, items: section.items.filter((item) => !primary.includes(item)) }))
    .filter((section) => section.items.length > 0);

  return (
    <nav
      aria-label="Main"
      className="md:hidden fixed z-40 bottom-0 inset-x-0 border-t bg-card/90 backdrop-blur-xl pb-[env(safe-area-inset-bottom)]"
    >
      <ul className="flex">
        {primary.map((item) => (
          <li key={item.path} className="flex-1">
            <NavLink to={item.path} className={({ isActive }) => bottomLinkClass(isActive)}>
              {({ isActive }) => (
                <>
                  {isActive && <span className="absolute top-0 h-0.5 w-8 rounded-full bg-primary" aria-hidden="true" />}
                  <item.icon className="size-5" />
                  <span>{item.shortName ?? item.name}</span>
                </>
              )}
            </NavLink>
          </li>
        ))}
        <li className="flex-1">
          <button type="button" onClick={() => setMoreOpen(true)} className={bottomLinkClass(moreActive)} aria-haspopup="dialog">
            {moreActive && <span className="absolute top-0 h-0.5 w-8 rounded-full bg-primary" aria-hidden="true" />}
            <span className="relative">
              <Ellipsis className="size-5" />
              {unread > 0 && <span className="absolute -right-1 -top-0.5 size-2 rounded-full bg-rose-500" aria-hidden="true" />}
            </span>
            <span>More</span>
          </button>
        </li>
      </ul>

      <Dialog open={moreOpen} onOpenChange={setMoreOpen}>
        <DialogContent side="bottom" className="max-h-[88dvh] px-4">
          <div className="mx-auto -mt-2 mb-4 h-1 w-10 rounded-full bg-muted-foreground/30" aria-hidden="true" />
          <DialogTitle className="px-2.5 mb-1">Everything</DialogTitle>
          <DialogDescription className="sr-only">All pages in Style Matrix</DialogDescription>
          <div className="mt-4">
            <SectionList sections={rest} onNavigate={() => setMoreOpen(false)} />
          </div>
          <div className="mt-5 border-t pt-3 space-y-0.5">
            {account.map((item) => (
              <SidebarLink
                key={item.path}
                item={item}
                onNavigate={() => setMoreOpen(false)}
                badge={item.path === "/notifications" ? unread : undefined}
              />
            ))}
          </div>
          <div className="mt-4 flex items-center justify-between gap-3 border-t pt-4 px-2.5">
            <PlanBadge />
            <div className="flex items-center gap-1">
              <ThemeToggle />
              <button type="button" onClick={logout} aria-label="Sign out" className={iconButton}>
                <LogOut className="size-[18px]" />
              </button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </nav>
  );
}
