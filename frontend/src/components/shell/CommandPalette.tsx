import { useApi } from "@/hooks/useApi";
import { getCategoryName } from "@/lib/categories";
import type { NavItem } from "@/lib/navigation";
import { useColorScheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import type { ClothingItem, ItemsResponse } from "@/types";
import { ArrowRight, CornerDownLeft, MessageCircle, Moon, Search, Shirt, Sparkles, Sun, type LucideIcon } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

interface Command {
  id: string;
  group: "Pages" | "Actions" | "Wardrobe";
  label: string;
  hint?: string;
  icon?: LucideIcon;
  image?: string;
  run: () => void;
}

const MAX_ITEMS = 8;

const matches = (text: string, query: string) => {
  const haystack = text.toLowerCase();
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((word) => haystack.includes(word));
};

// Ctrl/Cmd+K: jump to any page, run a quick action or find a piece of clothing
export default function CommandPalette({ open, onOpenChange, pages, chatEnabled }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pages: NavItem[];
  chatEnabled: boolean;
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          className="fixed left-1/2 top-[12vh] z-50 w-[calc(100%-1.5rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-2xl border bg-popover text-popover-foreground shadow-2xl outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95"
        >
          <DialogPrimitive.Title className="sr-only">Search Style Matrix</DialogPrimitive.Title>
          {open && <PaletteBody pages={pages} chatEnabled={chatEnabled} close={() => onOpenChange(false)} />}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

function PaletteBody({ pages, chatEnabled, close }: { pages: NavItem[]; chatEnabled: boolean; close: () => void }) {
  const navigate = useNavigate();
  const { apiJson, isReady } = useApi();
  const { resolved, toggle } = useColorScheme();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [items, setItems] = useState<ClothingItem[] | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const listId = useId();

  // The wardrobe loads once per open; 100 pieces is plenty to search on the client
  useEffect(() => {
    if (!isReady) return;
    let isCurrent = true;
    apiJson<ItemsResponse>("/wardrobe/items?limit=100")
      .then((data) => {
        if (isCurrent) setItems(data.results);
      })
      .catch(() => {
        if (isCurrent) setItems([]);
      });
    return () => {
      isCurrent = false;
    };
  }, [apiJson, isReady]);

  const go = (path: string, state?: unknown) => {
    close();
    navigate(path, state ? { state } : undefined);
  };

  const commands = useMemo<Command[]>(() => {
    const text = query.trim();
    const list: Command[] = pages
      .filter((page) => !text || matches(`${page.name} ${page.path}`, text))
      .map((page) => ({ id: `page:${page.path}`, group: "Pages", label: page.name, icon: page.icon, run: () => go(page.path) }));

    const actions: Command[] = [];
    if (text && chatEnabled) {
      actions.push({
        id: "action:chat",
        group: "Actions",
        label: `Ask the stylist: "${text}"`,
        icon: MessageCircle,
        run: () => go(`/chat?prompt=${encodeURIComponent(text)}`),
      });
    }
    if (!text || matches("outfit ideas suggest today wear", text)) {
      actions.push({ id: "action:ideas", group: "Actions", label: "Get outfit ideas", icon: Sparkles, run: () => go("/outfits") });
    }
    if (!text || matches("theme dark light mode appearance", text)) {
      actions.push({
        id: "action:theme",
        group: "Actions",
        label: resolved === "dark" ? "Switch to light theme" : "Switch to dark theme",
        icon: resolved === "dark" ? Sun : Moon,
        run: () => {
          toggle();
          close();
        },
      });
    }

    const clothes: Command[] = text && items
      ? items
          .filter((item) => matches(`${item.name ?? ""} ${getCategoryName(item.category)}`, text))
          .slice(0, MAX_ITEMS)
          .map((item) => ({
            id: `item:${item.id}`,
            group: "Wardrobe",
            label: item.name || getCategoryName(item.category),
            hint: item.in_wash ? "In the wash" : getCategoryName(item.category),
            image: item.image_url,
            run: () => go("/wardrobe", { editItem: item }),
          }))
      : [];

    return [...list, ...actions, ...clothes];
    // go/close are recreated each render but only call stable router functions
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, pages, items, chatEnabled, resolved]);

  const safeActive = Math.min(active, Math.max(commands.length - 1, 0));

  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${safeActive}"]`)?.scrollIntoView({ block: "nearest" });
  }, [safeActive]);

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((safeActive + 1) % Math.max(commands.length, 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((safeActive - 1 + commands.length) % Math.max(commands.length, 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      commands[safeActive]?.run();
    }
  };

  const groups = (["Pages", "Actions", "Wardrobe"] as const)
    .map((group) => ({ group, entries: commands.map((command, index) => ({ command, index })).filter(({ command }) => command.group === group) }))
    .filter(({ entries }) => entries.length > 0);

  return (
    <div>
      <div className="flex items-center gap-3 border-b px-4">
        <Search className="size-4 shrink-0 text-muted-foreground" />
        <input
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-activedescendant={commands[safeActive] ? `${listId}-${safeActive}` : undefined}
          aria-label="Search pages, actions and clothes"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          placeholder="Search pages, actions or your clothes..."
          className="h-14 w-full bg-transparent text-[0.9375rem] outline-none placeholder:text-muted-foreground"
        />
        <kbd className="hidden rounded-md border px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground sm:inline">Esc</kbd>
      </div>

      <div ref={listRef} id={listId} role="listbox" aria-label="Results" className="max-h-[min(60vh,26rem)] overflow-y-auto overscroll-contain p-2">
        {commands.length === 0 && (
          <p className="px-3 py-10 text-center text-sm text-muted-foreground">
            {items === null && query ? "Searching your wardrobe..." : "No matches. Try another word."}
          </p>
        )}
        {groups.map(({ group, entries }) => (
          <div key={group} role="group" aria-label={group} className="mb-1">
            <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{group}</p>
            {entries.map(({ command, index }) => (
              <Option
                key={command.id}
                id={`${listId}-${index}`}
                index={index}
                active={index === safeActive}
                onHover={() => setActive(index)}
                onSelect={command.run}
                hint={command.hint}
                leading={command.image ? (
                  <img src={command.image} alt="" loading="lazy" className="size-8 rounded-md bg-tile object-contain" />
                ) : command.icon ? (
                  <span className="grid size-8 place-items-center rounded-md bg-muted text-muted-foreground">
                    <command.icon className="size-4" />
                  </span>
                ) : (
                  <Shirt className="size-4" />
                )}
              >
                {command.label}
              </Option>
            ))}
          </div>
        ))}
      </div>

      <div className="hidden items-center gap-4 border-t px-4 py-2 text-[11px] text-muted-foreground sm:flex">
        <span className="inline-flex items-center gap-1"><kbd className="rounded border px-1">↑</kbd><kbd className="rounded border px-1">↓</kbd> to move</span>
        <span className="inline-flex items-center gap-1"><CornerDownLeft className="size-3" /> to open</span>
      </div>
    </div>
  );
}

function Option({ id, index, active, onHover, onSelect, leading, hint, children }: {
  id: string;
  index: number;
  active: boolean;
  onHover: () => void;
  onSelect: () => void;
  leading: ReactNode;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div
      id={id}
      data-index={index}
      role="option"
      aria-selected={active}
      onMouseMove={onHover}
      onClick={onSelect}
      className={cn(
        "flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm",
        active ? "bg-accent text-accent-foreground" : "text-foreground/90",
      )}
    >
      {leading}
      <span className="min-w-0 grow truncate">{children}</span>
      {hint && <span className="shrink-0 text-xs text-muted-foreground">{hint}</span>}
      {active && <ArrowRight className="size-3.5 shrink-0 text-muted-foreground" />}
    </div>
  );
}
