import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { FeatureDemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import { cn } from "@/lib/utils";
import { getCurrentWeather } from "@/lib/weather";
import type { Weather } from "@/types";
import { CloudSun, History, Loader2, Pencil, Plus, SendHorizontal, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ItemStrip, MessageBody, OutfitCard, ToolTrail } from "./assistant/ChatParts";
import { readEventStream } from "./assistant/stream";
import type { ChatMessage, ChatReply, ConversationDetail, ConversationSummary } from "./assistant/types";

const MAX_CHARS = 2000;
const QUICK_PROMPTS = [
  "What should I wear today?",
  "Outfit for a dinner date",
  "What haven't I worn in a while?",
  "Do I have anything navy?",
  "Something smart for the office",
  "What's my most worn piece?",
];

const emptyMessage = (id: string, content: string): ChatMessage => ({
  id, role: "user", content, created_at: new Date().toISOString(), item_ids: [], items: {}, outfits: [], tools: [],
});

const relativeDay = (iso: string) => {
  const then = new Date(iso);
  const days = Math.floor((Date.now() - then.getTime()) / 86_400_000);
  if (days <= 0) return then.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (days === 1) return "Yesterday";
  if (days < 7) return then.toLocaleDateString([], { weekday: "short" });
  return then.toLocaleDateString([], { month: "short", day: "numeric" });
};

export default function Chat() {
  const { apiFetch, apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeId = searchParams.get("c") ? Number(searchParams.get("c")) : null;

  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null);
  const [listError, setListError] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadedId, setLoadedId] = useState<number | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [weather, setWeather] = useState<Weather | null>(null);
  const [loadingWeather, setLoadingWeather] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [renaming, setRenaming] = useState<ConversationSummary | null>(null);
  const [renameText, setRenameText] = useState("");
  const [deleting, setDeleting] = useState<ConversationSummary | null>(null);
  // Card key ("<message id>-<index>") -> outfit_key from logging it, for Undo
  const [worn, setWorn] = useState<Record<string, string | null>>({});
  const [saved, setSaved] = useState<Record<string, boolean>>({});
  const [busyCard, setBusyCard] = useState<string | null>(null);

  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const promptHandled = useRef(false);

  const loadingConversation = activeId !== null && loadedId !== activeId && !loadError;
  const activeConversation = useMemo(
    () => conversations?.find((conversation) => conversation.id === activeId) ?? null,
    [conversations, activeId],
  );

  const upsertConversation = useCallback((summary: ConversationSummary) => {
    setConversations((current) => {
      const rest = (current ?? []).filter((conversation) => conversation.id !== summary.id);
      const previous = current?.find((conversation) => conversation.id === summary.id);
      return [{ ...previous, ...summary, preview: summary.preview ?? previous?.preview ?? null }, ...rest];
    });
  }, []);

  // Conversation list
  useEffect(() => {
    if (!isReady) return;
    let cancelled = false;
    apiJson<{ results: ConversationSummary[] }>("/assistant/conversations")
      .then((data) => !cancelled && setConversations(data.results))
      .catch((error) => {
        console.error(error);
        if (!cancelled) setListError(true);
      });
    return () => { cancelled = true; };
  }, [apiJson, isReady]);

  // Messages of the open conversation
  useEffect(() => {
    if (!isReady || activeId === null || activeId === loadedId) return;
    let cancelled = false;
    apiJson<ConversationDetail>(`/assistant/conversations/${activeId}`)
      .then((data) => {
        if (cancelled) return;
        setMessages(data.messages);
        setLoadedId(data.id);
        setLoadError(false);
      })
      .catch((error) => {
        console.error(error);
        if (!cancelled) setLoadError(true);
      });
    return () => { cancelled = true; };
  }, [apiJson, isReady, activeId, loadedId]);

  // Weather is only read without asking when location access was already granted
  useEffect(() => {
    let cancelled = false;
    navigator.permissions?.query({ name: "geolocation" as PermissionName })
      .then((permission) => permission.state === "granted" ? getCurrentWeather() : null)
      .then((current) => { if (current && !cancelled) setWeather(current); })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, status]);

  const askForWeather = async () => {
    setLoadingWeather(true);
    try {
      setWeather(await getCurrentWeather());
    } catch (error) {
      console.error(error);
      showToast("Couldn't get your weather. Check that location access is allowed.", { isError: true });
    } finally {
      setLoadingWeather(false);
    }
  };

  const openConversation = (id: number | null) => {
    setHistoryOpen(false);
    setLoadError(false);
    if (id === null) {
      setMessages([]);
      setLoadedId(null);
      setSearchParams({});
      setTimeout(() => inputRef.current?.focus(), 0);
      return;
    }
    if (id !== activeId) {
      setMessages([]);
      setSearchParams({ c: String(id) });
    }
  };

  const send = useCallback(async (text: string) => {
    const content = text.trim().slice(0, MAX_CHARS);
    if (!content || sending) return;
    const tempId = `pending-${Date.now()}`;
    setMessages((current) => [...current, emptyMessage(tempId, content)]);
    setInput("");
    setSending(true);
    setStatus("Thinking");
    try {
      const response = await apiFetch("/assistant/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: content, conversation_id: activeId, weather }),
      });
      let reply = null as ChatReply | null;
      let failure = null as string | null;
      await readEventStream(response, ({ event, data }) => {
        if (event === "conversation") {
          const summary = data as ConversationSummary;
          if (activeId === null) {
            setLoadedId(summary.id);
            setSearchParams({ c: String(summary.id) }, { replace: true });
          }
          upsertConversation(summary);
        } else if (event === "tool") {
          setStatus((data as { label: string }).label);
        } else if (event === "message") {
          reply = data as ChatReply;
        } else if (event === "error") {
          failure = (data as { detail: string }).detail;
        }
      });
      if (!reply) throw new Error(failure ?? "The stylist could not answer. Please try again.");
      const { message, conversation } = reply;
      setMessages((current) => [...current, message]);
      upsertConversation({ ...conversation, preview: message.content.replace(/\[item:\d+\]/g, "").slice(0, 120) });
    } catch (error) {
      console.error(error);
      setMessages((current) => current.filter((message) => message.id !== tempId));
      setInput(content);
      if (!(error instanceof ApiError && error.upgrade)) {
        showToast(errorMessage(error, "The stylist could not answer. Please try again."), { isError: true });
      }
    } finally {
      setSending(false);
      setStatus(null);
    }
  }, [activeId, apiFetch, sending, setSearchParams, showToast, upsertConversation, weather]);

  // /chat?prompt=... from other screens asks straight away, in a new conversation
  useEffect(() => {
    const prompt = searchParams.get("prompt");
    if (!prompt || promptHandled.current || !isReady) return;
    // The ref is set inside the timer: StrictMode runs this effect twice and the
    // cleanup cancels the first timer, so setting it earlier would skip the send
    const timer = setTimeout(() => {
      if (promptHandled.current) return;
      promptHandled.current = true;
      send(prompt);
      setSearchParams({}, { replace: true });
    }, 0);
    return () => clearTimeout(timer);
  }, [isReady, searchParams, send, setSearchParams]);

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    send(input);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send(input);
    }
  };

  const wearOutfit = async (key: string, itemIds: number[]) => {
    setBusyCard(key);
    try {
      const { outfit_key } = await apiJson<{ outfit_key: string }>("/wardrobe/wear-today", "POST", { item_ids: itemIds });
      setWorn((current) => ({ ...current, [key]: outfit_key }));
      showToast("Outfit logged, and these clothes are now in the wash.", {
        action: { label: "Undo", onClick: () => undoWear(key, outfit_key) },
      });
    } catch (error) {
      showToast(errorMessage(error, "Couldn't log this outfit. Please try again."), { isError: true });
    } finally {
      setBusyCard(null);
    }
  };

  const undoWear = async (key: string, outfitKey: string) => {
    setBusyCard(key);
    try {
      await apiJson("/wardrobe/undo-wear", "POST", { outfit_key: outfitKey });
      setWorn((current) => ({ ...current, [key]: null }));
      showToast("Wear undone.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't undo that. Please try again."), { isError: true });
    } finally {
      setBusyCard(null);
    }
  };

  const saveOutfit = async (key: string, itemIds: number[]) => {
    setSaved((current) => ({ ...current, [key]: true }));
    try {
      const name = activeConversation?.title && activeConversation.title !== "New chat" ? activeConversation.title.slice(0, 60) : "Stylist pick";
      await apiJson("/wardrobe/saved-outfits", "POST", { name, item_ids: itemIds });
      showToast("Outfit saved.");
    } catch (error) {
      setSaved((current) => ({ ...current, [key]: false }));
      showToast(errorMessage(error, "Couldn't save this outfit. Please try again."), { isError: true });
    }
  };

  const renameConversation = async () => {
    if (!renaming || !renameText.trim()) return;
    const target = renaming;
    setRenaming(null);
    upsertConversation({ ...target, title: renameText.trim() });
    try {
      const updated = await apiJson<ConversationSummary>(`/assistant/conversations/${target.id}`, "PATCH", { title: renameText.trim() });
      upsertConversation(updated);
    } catch (error) {
      upsertConversation(target);
      showToast(errorMessage(error, "Couldn't rename this chat."), { isError: true });
    }
  };

  const deleteConversation = async () => {
    if (!deleting) return;
    const target = deleting;
    setDeleting(null);
    const before = conversations;
    setConversations((current) => (current ?? []).filter((conversation) => conversation.id !== target.id));
    if (target.id === activeId) openConversation(null);
    try {
      await apiJson(`/assistant/conversations/${target.id}`, "DELETE");
      showToast("Chat deleted.");
    } catch (error) {
      setConversations(before);
      showToast(errorMessage(error, "Couldn't delete this chat."), { isError: true });
    }
  };

  const conversationList = (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between gap-2 p-3">
        <h3 className="text-sm font-semibold">Chats</h3>
        <Button size="sm" variant="outline" onClick={() => openConversation(null)}>
          <Plus /> New chat
        </Button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {conversations === null && !listError && (
          <div className="space-y-2 px-1" aria-busy="true" aria-label="Loading chats">
            {[0, 1, 2].map((index) => <div key={index} className="h-12 skeleton rounded-lg" />)}
          </div>
        )}
        {listError && <p className="px-2 text-sm text-muted-foreground">Couldn't load your chats.</p>}
        {conversations?.length === 0 && (
          <p className="px-2 text-sm text-muted-foreground">Your chats with the stylist will appear here.</p>
        )}
        <ul className="space-y-1">
          {conversations?.map((conversation) => (
            <li key={conversation.id} className="group relative">
              <button
                onClick={() => openConversation(conversation.id)}
                className={cn(
                  "w-full rounded-lg px-3 py-2 pr-16 text-left transition-colors hover:bg-accent/60",
                  conversation.id === activeId && "bg-accent",
                )}
                aria-current={conversation.id === activeId ? "true" : undefined}
              >
                <span className="block truncate text-sm font-medium">{conversation.title}</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {relativeDay(conversation.updated_at)}{conversation.preview ? ` · ${conversation.preview}` : ""}
                </span>
              </button>
              <div className="absolute right-1.5 top-1/2 flex -translate-y-1/2 gap-0.5 opacity-100 transition-opacity lg:opacity-0 lg:group-hover:opacity-100 lg:group-focus-within:opacity-100">
                <Button size="icon-xs" variant="ghost" aria-label={`Rename ${conversation.title}`}
                  onClick={() => { setRenaming(conversation); setRenameText(conversation.title); }}>
                  <Pencil />
                </Button>
                <Button size="icon-xs" variant="ghost" aria-label={`Delete ${conversation.title}`} onClick={() => setDeleting(conversation)}>
                  <Trash2 />
                </Button>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );

  const showWelcome = activeId === null && messages.length === 0;

  return (
    <div className="flex h-[calc(100dvh-10.75rem)] gap-4 md:h-[calc(100dvh-8.5rem)]">
      <aside className="hidden w-72 shrink-0 flex-col overflow-hidden rounded-2xl border bg-card/60 backdrop-blur lg:flex" aria-label="Chat history">
        {conversationList}
      </aside>

      <section className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border bg-card/60 backdrop-blur" aria-label="Stylist chat">
        <header className="flex items-center gap-2 border-b px-3 py-2.5 sm:px-4">
          <Button size="icon-sm" variant="ghost" className="lg:hidden" aria-label="Chat history" onClick={() => setHistoryOpen(true)}>
            <History />
          </Button>
          <div className="min-w-0 flex-1">
            <h2 className="truncate font-semibold">{activeConversation?.title ?? (activeId ? "Chat" : "Stylist chat")}</h2>
            <p className="truncate text-xs text-muted-foreground">Knows every piece in your wardrobe</p>
          </div>
          <FeatureDemoBadge feature="chat_stylist" />
          {weather ? (
            <span className="hidden items-center gap-1 rounded-full border px-2 py-1 text-xs text-muted-foreground sm:inline-flex" title="Used for outfit suggestions">
              <CloudSun className="size-3.5" aria-hidden /> {Math.round(weather.temperature)}°C · {weather.condition}
            </span>
          ) : (
            <Button size="sm" variant="ghost" onClick={askForWeather} disabled={loadingWeather} className="hidden sm:inline-flex">
              {loadingWeather ? <Loader2 className="animate-spin" /> : <CloudSun />} Use my weather
            </Button>
          )}
          <Button size="icon-sm" variant="outline" className="lg:hidden" aria-label="New chat" onClick={() => openConversation(null)}>
            <Plus />
          </Button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-4 sm:px-6" aria-live="polite" aria-busy={sending || loadingConversation}>
          {showWelcome && (
            <div className="mx-auto flex max-w-xl flex-col items-center py-8 text-center sm:py-14">
              <div className="mb-4 flex size-14 items-center justify-center rounded-2xl bg-linear-to-br from-indigo-500 to-rose-500 shadow-lg">
                <Sparkles className="size-7 text-white" aria-hidden />
              </div>
              <h3 className="text-xl font-semibold">What are we dressing for?</h3>
              <p className="mt-1 text-sm text-muted-foreground">
                Ask for outfits, find pieces, log what you wore, or see what you're neglecting.
              </p>
              <div className="mt-6 grid w-full gap-2 sm:grid-cols-2">
                {QUICK_PROMPTS.map((prompt) => (
                  <button key={prompt} onClick={() => send(prompt)} disabled={sending}
                    className="rounded-xl border bg-background/50 px-4 py-3 text-left text-sm transition-colors hover:border-indigo-400/50 hover:bg-accent/50 disabled:opacity-50">
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {loadingConversation && (
            <div className="flex justify-center py-16" aria-label="Loading chat">
              <Loader2 className="size-6 animate-spin text-muted-foreground" />
            </div>
          )}
          {loadError && (
            <div className="py-16 text-center text-sm text-muted-foreground">
              <p>Couldn't open this chat.</p>
              <Button className="mt-3" size="sm" variant="outline" onClick={() => openConversation(null)}>Start a new one</Button>
            </div>
          )}

          {!loadingConversation && !loadError && (
            <ol className="mx-auto max-w-3xl space-y-5">
              {messages.map((message) => (
                <li key={message.id} className={cn("flex gap-3", message.role === "user" && "justify-end")}>
                  {message.role === "assistant" && (
                    <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-linear-to-br from-indigo-500 to-rose-500" aria-hidden>
                      <Sparkles className="size-4 text-white" />
                    </div>
                  )}
                  <div className={cn(
                    "min-w-0 text-sm",
                    message.role === "user"
                      ? "max-w-[85%] rounded-2xl rounded-br-md bg-indigo-500 px-4 py-2.5 text-white sm:max-w-[75%]"
                      : "max-w-[calc(100%-2.75rem)] flex-1",
                  )}>
                    <span className="sr-only">{message.role === "user" ? "You said:" : "Stylist:"}</span>
                    {message.role === "user" ? <p className="whitespace-pre-wrap">{message.content}</p> : <MessageBody message={message} />}
                    {message.role === "assistant" && (
                      <>
                        <ItemStrip message={message} />
                        {message.outfits.map((outfit, index) => {
                          const key = `${message.id}-${index}`;
                          const isLog = outfit.kind === "worn";
                          const wornKey = isLog ? (key in worn ? worn[key] : outfit.outfit_key ?? null) : worn[key];
                          const suggestionIndex = message.outfits.slice(0, index).filter((o) => o.kind === "suggestion").length;
                          return (
                            <OutfitCard
                              key={key}
                              outfit={outfit}
                              items={message.items}
                              index={suggestionIndex}
                              busy={busyCard === key}
                              worn={!!wornKey}
                              saved={!!saved[key]}
                              onWear={() => wearOutfit(key, outfit.item_ids)}
                              onSave={() => saveOutfit(key, outfit.item_ids)}
                              onUndo={() => wornKey && undoWear(key, wornKey)}
                            />
                          );
                        })}
                        <ToolTrail tools={message.tools} />
                      </>
                    )}
                  </div>
                </li>
              ))}
              {sending && (
                <li className="flex gap-3" aria-label="The stylist is answering">
                  <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-linear-to-br from-indigo-500 to-rose-500" aria-hidden>
                    <Sparkles className="size-4 text-white" />
                  </div>
                  <div className="flex items-center gap-2 rounded-2xl border bg-background/60 px-4 py-2.5 text-sm text-muted-foreground">
                    <span className="flex gap-1" aria-hidden>
                      {[0, 150, 300].map((delay) => (
                        <span key={delay} className="size-1.5 animate-bounce rounded-full bg-indigo-300" style={{ animationDelay: `${delay}ms` }} />
                      ))}
                    </span>
                    {status ?? "Thinking"}…
                  </div>
                </li>
              )}
            </ol>
          )}
          <div ref={endRef} />
        </div>

        <form onSubmit={handleSubmit} className="border-t bg-background/40 p-3 sm:p-4">
          {!showWelcome && messages.length > 0 && !sending && (
            <div className="mx-auto mb-2 flex max-w-3xl gap-2 overflow-x-auto pb-1">
              {QUICK_PROMPTS.slice(0, 4).map((prompt) => (
                <button key={prompt} type="button" onClick={() => send(prompt)}
                  className="shrink-0 rounded-full border px-3 py-1 text-xs text-muted-foreground transition-colors hover:border-indigo-400/50 hover:text-foreground">
                  {prompt}
                </button>
              ))}
            </div>
          )}
          <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border bg-card px-3 py-2 focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/40">
            <label htmlFor="chat-input" className="sr-only">Message the stylist</label>
            <textarea
              id="chat-input"
              ref={inputRef}
              value={input}
              onChange={(event) => setInput(event.target.value.slice(0, MAX_CHARS))}
              onKeyDown={handleKeyDown}
              rows={1}
              placeholder="Ask about outfits, pieces or what you wore…"
              className="max-h-40 min-h-9 flex-1 resize-none bg-transparent py-1.5 text-base outline-none placeholder:text-muted-foreground md:text-sm field-sizing-content"
            />
            <Button type="submit" size="icon-sm" disabled={!input.trim() || sending} aria-label="Send message" className="rounded-xl">
              {sending ? <Loader2 className="animate-spin" /> : <SendHorizontal />}
            </Button>
          </div>
          <p className="mx-auto mt-1.5 max-w-3xl text-center text-[11px] text-muted-foreground">
            Enter to send · Shift+Enter for a new line
          </p>
        </form>
      </section>

      <Dialog open={historyOpen} onOpenChange={setHistoryOpen}>
        <DialogContent side="bottom" className="flex max-h-[80vh] flex-col p-0 pt-4">
          <DialogHeader className="px-4">
            <DialogTitle>Chat history</DialogTitle>
            <DialogDescription className="sr-only">Open an earlier conversation or start a new one.</DialogDescription>
          </DialogHeader>
          {conversationList}
        </DialogContent>
      </Dialog>

      <Dialog open={renaming !== null} onOpenChange={(open) => !open && setRenaming(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Rename chat</DialogTitle>
            <DialogDescription>Give this conversation a name you'll recognise.</DialogDescription>
          </DialogHeader>
          <form onSubmit={(event) => { event.preventDefault(); renameConversation(); }} className="space-y-4">
            <Input aria-label="Chat name" value={renameText} maxLength={120} onChange={(event) => setRenameText(event.target.value)} autoFocus />
            <DialogFooter>
              <DialogClose asChild><Button type="button" variant="ghost">Cancel</Button></DialogClose>
              <Button type="submit" disabled={!renameText.trim()}>Save</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={deleting !== null} onOpenChange={(open) => !open && setDeleting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this chat?</DialogTitle>
            <DialogDescription>"{deleting?.title}" and its messages will be removed. Your clothes and outfits stay as they are.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild><Button variant="ghost">Cancel</Button></DialogClose>
            <Button variant="destructive" onClick={deleteConversation}>Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

