import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { copyText } from "@/lib/social/format";
import type { PublicProfileSettings } from "@/lib/social/types";
import { Check, Copy, ExternalLink, Globe, Loader2, Lock, ShieldCheck, Trash2, Users, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

const BIO_MAX = 500;
const HANDLE_PATTERN = /^[a-z0-9](?:[a-z0-9_.]{1,28}[a-z0-9])$/;

interface Availability {
  handle: string;
  available: boolean;
  reason: string | null;
}

const normalize = (value: string) => value.trim().replace(/^@/, "").toLowerCase();

function Toggle({ id, checked, disabled, onChange, label, description, icon: Icon }: {
  id: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (value: boolean) => void;
  label: string;
  description: string;
  icon: typeof Globe;
}) {
  return (
    <div className={`flex items-start gap-3 rounded-xl border p-4 ${disabled ? "opacity-60" : ""}`}>
      <Icon className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden />
      <div className="grow">
        <label htmlFor={id} className="text-sm font-medium cursor-pointer">{label}</label>
        <p id={`${id}-description`} className="mt-1 text-xs text-muted-foreground">{description}</p>
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-describedby={`${id}-description`}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed ${
          checked ? "bg-indigo-500" : "bg-muted"
        }`}
      >
        <span className={`absolute top-0.5 left-0.5 size-5 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-5" : ""}`} />
      </button>
    </div>
  );
}

export default function LookbookProfileForm({ profile, onSaved, onDeleted }: {
  profile: PublicProfileSettings;
  onSaved: (profile: PublicProfileSettings) => void;
  onDeleted: () => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [handle, setHandle] = useState(profile.handle ?? "");
  const [displayName, setDisplayName] = useState(profile.display_name ?? "");
  const [bio, setBio] = useState(profile.bio ?? "");
  const [isPublic, setIsPublic] = useState(profile.is_public);
  const [showInTwins, setShowInTwins] = useState(profile.show_in_twins);
  const [availability, setAvailability] = useState<Availability | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const wanted = normalize(handle);
  const formatValid = HANDLE_PATTERN.test(wanted) && !wanted.includes("..");
  const unchanged = wanted === profile.handle;

  // Debounced availability check while typing
  useEffect(() => {
    if (!formatValid || unchanged) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      apiJson<Availability>(`/social/handles/${encodeURIComponent(wanted)}/available`)
        .then((result) => { if (!cancelled) setAvailability(result); })
        .catch(() => { if (!cancelled) setAvailability(null); });
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [apiJson, wanted, formatValid, unchanged]);

  const current = availability?.handle === wanted ? availability : null;
  let handleStatus: { tone: "ok" | "bad" | "wait" | "none"; text: string };
  if (!wanted) handleStatus = { tone: "none", text: "Your page will live at /p/u/your-handle" };
  else if (!formatValid) handleStatus = { tone: "bad", text: "3-30 lowercase letters, numbers, dots or underscores" };
  else if (unchanged) handleStatus = { tone: "ok", text: "This is your handle" };
  else if (!current) handleStatus = { tone: "wait", text: "Checking..." };
  else if (current.available) handleStatus = { tone: "ok", text: "Available" };
  else handleStatus = { tone: "bad", text: current.reason || "Not available" };

  const canSave = formatValid && handleStatus.tone !== "bad" && !saving;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSave) return;
    setSaving(true);
    try {
      const saved = await apiJson<PublicProfileSettings>("/social/profile", "PUT", {
        handle: wanted,
        display_name: displayName.trim() || null,
        bio: bio.trim() || null,
        is_public: isPublic,
        show_in_twins: isPublic && showInTwins,
      });
      setShowInTwins(saved.show_in_twins);
      onSaved(saved);
      showToast(saved.is_public ? "Profile saved. Your lookbook is public." : "Profile saved. Your lookbook is private.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't save your profile."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  const copyLink = async () => {
    if (!profile.public_url) return;
    showToast((await copyText(profile.public_url)) ? "Link copied" : "Couldn't copy the link", { isError: false });
  };

  const remove = async () => {
    setDeleting(true);
    try {
      await apiJson("/social/profile", "DELETE");
      setConfirmOpen(false);
      onDeleted();
      showToast("Public profile deleted and lookbook unpublished");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't delete your profile."), { isError: true });
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <form onSubmit={submit} className="rounded-2xl border bg-card p-5 md:p-6 space-y-5">
        <div className="space-y-2">
          <Label htmlFor="lookbook-handle">Handle</Label>
          <div className="relative">
            <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm text-muted-foreground">@</span>
            <Input
              id="lookbook-handle"
              value={handle}
              onChange={(event) => setHandle(event.target.value)}
              autoComplete="off"
              spellCheck={false}
              maxLength={31}
              placeholder="your.handle"
              aria-describedby="lookbook-handle-status"
              aria-invalid={handleStatus.tone === "bad"}
              className="pl-7"
            />
          </div>
          <p
            id="lookbook-handle-status"
            aria-live="polite"
            className={`flex items-center gap-1.5 text-xs ${
              handleStatus.tone === "ok" ? "text-success" : handleStatus.tone === "bad" ? "text-danger" : "text-muted-foreground"
            }`}
          >
            {handleStatus.tone === "ok" && <Check className="size-3.5" />}
            {handleStatus.tone === "bad" && <X className="size-3.5" />}
            {handleStatus.tone === "wait" && <Loader2 className="size-3.5 animate-spin" />}
            {handleStatus.text}
          </p>
        </div>

        <div className="space-y-2">
          <Label htmlFor="lookbook-name">Display name</Label>
          <Input id="lookbook-name" value={displayName} maxLength={60} onChange={(event) => setDisplayName(event.target.value)} placeholder="How your name appears" />
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label htmlFor="lookbook-bio">Bio</Label>
            <span className={`text-xs ${bio.length > BIO_MAX - 40 ? "text-warning" : "text-muted-foreground"}`} aria-live="polite">
              {bio.length}/{BIO_MAX}
            </span>
          </div>
          <Textarea id="lookbook-bio" value={bio} maxLength={BIO_MAX} rows={4} onChange={(event) => setBio(event.target.value)}
            placeholder="Minimal, monochrome, always in sneakers..." />
        </div>

        <div className="space-y-3">
          <Toggle
            id="lookbook-public"
            icon={Globe}
            checked={isPublic}
            onChange={(value) => {
              setIsPublic(value);
              if (!value) setShowInTwins(false);
            }}
            label="Make my lookbook public"
            description="Anyone with your link can see the outfits you add to your lookbook."
          />
          <Toggle
            id="lookbook-twins"
            icon={Users}
            checked={isPublic && showInTwins}
            disabled={!isPublic}
            onChange={setShowInTwins}
            label="Show me in style twins"
            description={isPublic
              ? "People with a similar wardrobe can find your lookbook, and you can find theirs."
              : "Make your lookbook public first. Twins link to each other's public pages."}
          />
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button type="submit" disabled={!canSave}>
            {saving && <Loader2 className="animate-spin" />}
            {profile.exists ? "Save changes" : "Create profile"}
          </Button>
          {profile.exists && (
            <Button type="button" variant="ghost" className="ml-auto text-danger hover:text-danger" onClick={() => setConfirmOpen(true)}>
              <Trash2 /> Delete profile
            </Button>
          )}
        </div>
      </form>

      <aside className="space-y-4">
        <div className="rounded-2xl border bg-card p-5">
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm font-semibold">Your public page</p>
            {profile.exists && profile.is_public
              ? <Badge variant="success"><Globe /> Public</Badge>
              : <Badge variant="outline"><Lock /> Private</Badge>}
          </div>
          {profile.exists && profile.is_public && profile.public_url ? (
            <>
              <p className="mt-3 break-all rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">{profile.public_url}</p>
              <div className="mt-3 flex gap-2">
                <Button size="sm" variant="secondary" onClick={copyLink}><Copy /> Copy link</Button>
                <Button size="sm" variant="ghost" asChild>
                  <a href={`/p/u/${profile.handle}`} target="_blank" rel="noreferrer"><ExternalLink /> Open</a>
                </Button>
              </div>
            </>
          ) : (
            <p className="mt-3 text-xs text-muted-foreground">Nobody can see your lookbook until you make it public.</p>
          )}
        </div>
        <div className="rounded-2xl border bg-card p-5">
          <p className="flex items-center gap-2 text-sm font-semibold"><ShieldCheck className="size-4 text-success" /> What others see</p>
          <ul className="mt-3 space-y-2 text-xs text-muted-foreground list-disc pl-4">
            <li>Only photos of the outfits you add, with your captions.</li>
            <li>Never item names, prices, brands or your wear history.</li>
            <li>Never the rest of your wardrobe.</li>
            <li>Turn it off or delete your profile at any time.</li>
          </ul>
        </div>
      </aside>

      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete your public profile?</DialogTitle>
            <DialogDescription>
              Your public page goes offline, your handle is released and every outfit is removed from your lookbook.
              Your saved outfits and wardrobe stay as they are.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild><Button variant="ghost">Keep it</Button></DialogClose>
            <Button variant="destructive" disabled={deleting} onClick={remove}>
              {deleting && <Loader2 className="animate-spin" />} Delete profile
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
