import OutfitCollage from "@/components/social/OutfitCollage";
import PollComposer from "@/components/social/PollComposer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, PageHeader, SkeletonGrid } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { copyText, relativeTime } from "@/lib/social/format";
import type { PollOwner, PollStatus } from "@/lib/social/types";
import { BarChart3, Check, Copy, Crown, ExternalLink, Lock, MessageCircle, Plus, Share2, Trash2, Users, Vote } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

const LIVE_REFRESH_MS = 8000;
const letter = (position: number) => String.fromCharCode(65 + position);

function StatusBadge({ status }: { status: PollStatus }) {
  if (status === "open") return <Badge variant="success"><span className="size-1.5 rounded-full bg-emerald-400 animate-pulse" />Live</Badge>;
  if (status === "closed") return <Badge variant="secondary"><Lock />Closed</Badge>;
  return <Badge variant="outline">Ended</Badge>;
}

function timeLeft(poll: PollOwner) {
  if (poll.status === "open") return `Closes ${relativeTime(poll.expires_at)}`;
  if (poll.status === "expired") return `Ended ${relativeTime(poll.expires_at)}`;
  return "Closed early";
}

function ShareBox({ url }: { url: string }) {
  const { showToast } = useToast();
  const [copied, setCopied] = useState(false);
  const canShare = typeof navigator !== "undefined" && typeof navigator.share === "function";

  const copy = async () => {
    if (await copyText(url)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } else {
      showToast("Couldn't copy. Select the link and copy it yourself.", { isError: true });
    }
  };

  return (
    <div className="flex flex-col gap-2 sm:flex-row">
      <input
        readOnly
        aria-label="Share link"
        value={url}
        onFocus={(event) => event.currentTarget.select()}
        className="h-9 min-w-0 flex-1 rounded-md border border-input bg-background/60 px-3 text-sm text-muted-foreground"
      />
      <div className="flex gap-2">
        <Button type="button" variant="secondary" onClick={copy} className="flex-1 sm:flex-none">
          {copied ? <Check /> : <Copy />} {copied ? "Copied" : "Copy"}
        </Button>
        {canShare && (
          <Button
            type="button"
            className="flex-1 sm:flex-none"
            onClick={() => navigator.share({ title: "Help me pick an outfit", url }).catch(() => undefined)}
          >
            <Share2 /> Share
          </Button>
        )}
      </div>
    </div>
  );
}

function PollDetail({ poll, onClose, onDelete }: { poll: PollOwner; onClose: () => void; onDelete: () => void }) {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <StatusBadge status={poll.status} />
        <span>{timeLeft(poll)}</span>
        <span aria-hidden>·</span>
        <span className="inline-flex items-center gap-1"><Users className="size-3.5" /> {poll.total_votes} vote{poll.total_votes === 1 ? "" : "s"}</span>
      </div>

      {poll.status === "open" && <ShareBox url={poll.share_url} />}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {poll.options.map((option) => {
          const winning = poll.leader === option.position;
          return (
            <div key={option.position} className={`relative overflow-hidden rounded-xl border bg-background/40 ${winning ? "border-amber-400/70 ring-1 ring-amber-400/40" : ""}`}>
              <span className="absolute left-2 top-2 z-10 grid size-6 place-items-center rounded-full bg-indigo-500 text-xs font-bold text-white">{letter(option.position)}</span>
              {winning && (
                <span className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded-full bg-amber-400 px-2 py-0.5 text-[11px] font-semibold text-black">
                  <Crown className="size-3" /> Leading
                </span>
              )}
              <OutfitCollage items={option.items} />
              <div className="space-y-1.5 p-3">
                <div className="flex items-baseline justify-between gap-2 text-sm">
                  <span className="truncate font-medium">{option.label || `Option ${letter(option.position)}`}</span>
                  <span className="tabular-nums font-semibold">{option.percent}%</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-muted" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={option.percent}
                  aria-label={`Option ${letter(option.position)} share of votes`}>
                  <div className={`h-full rounded-full transition-all duration-700 ${winning ? "bg-amber-400" : "bg-indigo-400"}`} style={{ width: `${option.percent}%` }} />
                </div>
                <p className="text-xs text-muted-foreground">{option.votes} vote{option.votes === 1 ? "" : "s"}</p>
              </div>
            </div>
          );
        })}
      </div>

      <section aria-label="Comments">
        <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><MessageCircle className="size-4" /> What friends said</h3>
        {poll.comments && poll.comments.length > 0 ? (
          <ul className="space-y-2 max-h-60 overflow-y-auto pr-1">
            {poll.comments.map((comment, index) => (
              <li key={index} className="flex gap-3 rounded-lg border bg-background/40 px-3 py-2 text-sm">
                {comment.position !== null && (
                  <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-indigo-500/20 text-[11px] font-bold text-brand-soft">{letter(comment.position)}</span>
                )}
                <span className="grow break-words">{comment.comment}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{relativeTime(comment.created_at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No comments yet. Voters can add a short note with their vote.</p>
        )}
      </section>

      <DialogFooter className="sm:justify-between">
        <Button type="button" variant="ghost" className="text-danger hover:text-danger" onClick={onDelete}><Trash2 /> Delete</Button>
        <div className="flex flex-col-reverse gap-2 sm:flex-row">
          <Button asChild variant="ghost">
            <a href={poll.share_url} target="_blank" rel="noreferrer"><ExternalLink /> Voter view</a>
          </Button>
          {poll.status === "open" && <Button type="button" variant="secondary" onClick={onClose}><Lock /> Close voting</Button>}
        </div>
      </DialogFooter>
    </div>
  );
}

export default function Polls() {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const [polls, setPolls] = useState<PollOwner[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState<PollOwner | null>(null);
  const [composerOpen, setComposerOpen] = useState(searchParams.get("new") === "1");
  const [justCreated, setJustCreated] = useState<PollOwner | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<PollOwner | null>(null);

  const initialItemSets = useMemo(() => (searchParams.get("options") || "")
    .split(",")
    .map((group) => group.split("-").map(Number).filter((id) => Number.isInteger(id) && id > 0))
    .filter((ids) => ids.length > 0), [searchParams]);

  const load = useCallback(() => apiJson<{ results: PollOwner[] }>("/social/polls")
    .then((data) => {
      setPolls(data.results);
      setLoadError("");
    })
    .catch((error) => setLoadError(errorMessage(error, "Couldn't load your polls."))), [apiJson]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load]);

  const openDetail = useCallback((id: number) => {
    apiJson<PollOwner>(`/social/polls/${id}`)
      .then(setDetail)
      .catch((error) => showToast(errorMessage(error, "Couldn't open that poll."), { isError: true }));
  }, [apiJson, showToast]);

  // Deep link from a notification: /polls?poll=ID
  const linkedPoll = Number(searchParams.get("poll"));
  useEffect(() => {
    if (isReady && linkedPoll > 0) openDetail(linkedPoll);
  }, [isReady, linkedPoll, openDetail]);

  // Live results while a poll is open on screen
  const detailId = detail?.id;
  const detailOpen = detail?.status === "open";
  useEffect(() => {
    if (!detailId || !detailOpen) return;
    const timer = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      apiJson<PollOwner>(`/social/polls/${detailId}`).then((fresh) => {
        setDetail(fresh);
        setPolls((current) => current?.map((poll) => (poll.id === fresh.id ? { ...poll, ...fresh } : poll)) ?? current);
      }).catch(() => undefined);
    }, LIVE_REFRESH_MS);
    return () => clearInterval(timer);
  }, [detailId, detailOpen, apiJson]);

  const closeDetail = () => {
    setDetail(null);
    if (searchParams.has("poll")) {
      searchParams.delete("poll");
      setSearchParams(searchParams, { replace: true });
    }
  };

  const setComposer = (open: boolean) => {
    setComposerOpen(open);
    if (!open && (searchParams.has("new") || searchParams.has("options"))) {
      searchParams.delete("new");
      searchParams.delete("options");
      setSearchParams(searchParams, { replace: true });
    }
  };

  const handleCreated = (poll: PollOwner) => {
    setComposer(false);
    setPolls((current) => [poll, ...(current ?? [])]);
    setJustCreated(poll);
  };

  const closePoll = async (poll: PollOwner) => {
    const previous = detail;
    setDetail({ ...poll, status: "closed" });
    try {
      const fresh = await apiJson<PollOwner>(`/social/polls/${poll.id}/close`, "POST");
      setDetail(fresh);
      setPolls((current) => current?.map((entry) => (entry.id === fresh.id ? fresh : entry)) ?? current);
      showToast("Voting closed. Friends can still see the results.");
    } catch (error) {
      setDetail(previous);
      showToast(errorMessage(error, "Couldn't close the poll."), { isError: true });
    }
  };

  const deletePoll = async (poll: PollOwner) => {
    const previous = polls;
    setConfirmDelete(null);
    closeDetail();
    setPolls((current) => current?.filter((entry) => entry.id !== poll.id) ?? current);
    try {
      await apiJson(`/social/polls/${poll.id}`, "DELETE");
      showToast("Poll deleted. Its link no longer works.");
    } catch (error) {
      setPolls(previous);
      showToast(errorMessage(error, "Couldn't delete the poll."), { isError: true });
    }
  };

  const openPolls = polls?.filter((poll) => poll.status === "open") ?? [];
  const pastPolls = polls?.filter((poll) => poll.status !== "open") ?? [];

  const pollCard = (poll: PollOwner) => {
    const leader = poll.leader !== null ? poll.options[poll.leader] : null;
    return (
      <button
        key={poll.id}
        type="button"
        onClick={() => openDetail(poll.id)}
        className="group flex flex-col overflow-hidden rounded-2xl border bg-card text-left transition hover:border-indigo-400/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <div className="grid grid-cols-4 gap-px bg-border">
          {poll.options.map((option) => (
            <div key={option.position} className="relative aspect-square bg-tile">
              {option.items[0] && <img src={option.items[0].url} alt="" loading="lazy" className="h-full w-full object-contain" />}
              <div className="absolute inset-x-0 bottom-0 h-1 bg-black/20">
                <div className="h-full bg-indigo-500" style={{ width: `${option.percent}%` }} />
              </div>
            </div>
          ))}
          {Array.from({ length: Math.max(0, 4 - poll.options.length) }, (_, index) => <div key={`pad-${index}`} className="aspect-square bg-muted/40" />)}
        </div>
        <div className="flex flex-1 flex-col gap-2 p-4">
          <div className="flex items-start justify-between gap-2">
            <p className="font-semibold leading-snug line-clamp-2">{poll.question}</p>
            <StatusBadge status={poll.status} />
          </div>
          <div className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1"><Users className="size-3.5" /> {poll.total_votes}</span>
            <span>{timeLeft(poll)}</span>
            {leader && poll.total_votes > 0 && (
              <span className="inline-flex items-center gap-1 text-warning"><Crown className="size-3.5" /> {leader.label || `Option ${letter(leader.position)}`}</span>
            )}
          </div>
        </div>
      </button>
    );
  };

  return (
    <div className="pb-8">
      <PageHeader title="Ask friends" description="Can't decide? Send a few outfits and let friends vote. No app or sign-up needed to vote.">
        <Button onClick={() => setComposer(true)}><Plus /> New poll</Button>
      </PageHeader>

      {loadError && !polls && (
        <EmptyState icon={BarChart3} title="Couldn't load your polls" description={loadError}>
          <Button variant="secondary" onClick={load}>Try again</Button>
        </EmptyState>
      )}

      {!polls && !loadError && <SkeletonGrid count={3} />}

      {polls && polls.length === 0 && (
        <EmptyState icon={Vote} title="No polls yet" description="Pick 2 to 4 outfits, share the link in your group chat, and watch the votes come in live.">
          <Button onClick={() => setComposer(true)}><Plus /> Create your first poll</Button>
        </EmptyState>
      )}

      {openPolls.length > 0 && (
        <section aria-label="Live polls" className="mb-8">
          <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted-foreground">Live</h3>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">{openPolls.map(pollCard)}</div>
        </section>
      )}

      {pastPolls.length > 0 && (
        <section aria-label="Past polls">
          <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted-foreground">Past</h3>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">{pastPolls.map(pollCard)}</div>
        </section>
      )}

      <PollComposer open={composerOpen} onOpenChange={setComposer} initialItemSets={initialItemSets} onCreated={handleCreated} />

      <Dialog open={!!justCreated} onOpenChange={(open) => !open && setJustCreated(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Your poll is live</DialogTitle>
            <DialogDescription>Send this link to friends. They'll see only the outfit photos, and each browser can vote once.</DialogDescription>
          </DialogHeader>
          {justCreated && <ShareBox url={justCreated.share_url} />}
          <DialogFooter>
            <Button variant="secondary" onClick={() => {
              const poll = justCreated;
              setJustCreated(null);
              if (poll) setDetail(poll);
            }}>See results</Button>
            <Button onClick={() => setJustCreated(null)}>Done</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!detail} onOpenChange={(open) => !open && closeDetail()}>
        <DialogContent side="bottom" className="md:inset-x-auto md:left-1/2 md:bottom-auto md:top-1/2 md:w-[calc(100%-2rem)] md:max-w-3xl md:-translate-x-1/2 md:-translate-y-1/2 md:rounded-2xl md:max-h-[90vh]">
          {detail && (
            <>
              <DialogHeader>
                <DialogTitle>{detail.question}</DialogTitle>
                <DialogDescription>{detail.status === "open" ? "Results update live." : "Final results."}</DialogDescription>
              </DialogHeader>
              <PollDetail poll={detail} onClose={() => closePoll(detail)} onDelete={() => setConfirmDelete(detail)} />
            </>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!confirmDelete} onOpenChange={(open) => !open && setConfirmDelete(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this poll?</DialogTitle>
            <DialogDescription>The votes and comments are removed and the share link stops working.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirmDelete(null)}>Keep it</Button>
            <Button variant="destructive" onClick={() => confirmDelete && deletePoll(confirmDelete)}>Delete poll</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
