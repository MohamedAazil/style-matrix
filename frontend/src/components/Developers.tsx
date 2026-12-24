import { CopyButton, Section, SkeletonBlocks, StatTile } from "@/components/moat/shared";
import { UsageChart } from "@/components/moat/UsageChart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { isFeatureEnabled, useFeatures } from "@/lib/features";
import { formatNumber, formatPercent, relativeTime, shortDate } from "@/lib/moat/format";
import type { ApiKeySummary, CreatedApiKey, DeveloperData, DeveloperUsage, Organization } from "@/lib/moat/types";
import { useResource } from "@/lib/moat/useResource";
import { cn } from "@/lib/utils";
import { Activity, AlertTriangle, BookOpen, Building2, CodeXml, Gauge, KeyRound, Pencil, Plus, ShieldCheck, Timer, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

const BACKEND_URL = import.meta.env.VITE_BACKEND_URL ?? "";
const API_BASE = `${BACKEND_URL}/api/b2b/v1`;

function OrganizationCard({ organization, onSaved }: { organization: Organization | null; onSaved: (org: Organization) => void }) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(organization?.name ?? "");
  const [saving, setSaving] = useState(false);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    try {
      onSaved(await apiJson<Organization>("/moat/developer/organization", "PUT", { name: name.trim() }));
      setEditing(false);
      showToast("Organization saved");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't save the organization."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Section title="Organization" description="Shown on your keys and invoices.">
      {editing ? (
        <form onSubmit={save} className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <div className="grow space-y-1.5">
            <Label htmlFor="org-name">Organization name</Label>
            <Input id="org-name" value={name} maxLength={80} onChange={(event) => setName(event.target.value)} autoFocus />
          </div>
          <div className="flex gap-2">
            <Button type="button" variant="outline" onClick={() => setEditing(false)}>Cancel</Button>
            <Button type="submit" disabled={saving || !name.trim()}>{saving ? "Saving…" : "Save"}</Button>
          </div>
        </form>
      ) : (
        <div className="flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-indigo-500/15 text-brand"><Building2 className="size-5" /></span>
            <div className="min-w-0">
              <p className="truncate font-medium">{organization?.name ?? "No organization yet"}</p>
              <p className="text-xs text-muted-foreground">
                {organization ? `Created ${shortDate(organization.created_at)}` : "One is created with your first key."}
              </p>
            </div>
          </div>
          <Button variant="outline" size="sm" onClick={() => { setName(organization?.name ?? ""); setEditing(true); }}>
            <Pencil />{organization ? "Rename" : "Name it"}
          </Button>
        </div>
      )}
    </Section>
  );
}

function CreateKeyDialog({ open, onOpenChange, maxRate, onCreated }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  maxRate: number;
  onCreated: (key: CreatedApiKey) => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [name, setName] = useState("");
  const [rate, setRate] = useState("60");
  const [quota, setQuota] = useState("");
  const [saving, setSaving] = useState(false);
  const [created, setCreated] = useState<CreatedApiKey | null>(null);

  const change = (next: boolean) => {
    if (!next) {
      setCreated(null);
      setName("");
      setRate("60");
      setQuota("");
    }
    onOpenChange(next);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    try {
      const key = await apiJson<CreatedApiKey>("/moat/developer/keys", "POST", {
        name: name.trim(),
        rate_limit_per_minute: Number(rate) || 60,
        monthly_quota: quota ? Number(quota) : null,
      });
      setCreated(key);
      onCreated(key);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't create the key."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogContent>
        {created ? (
          <>
            <DialogHeader>
              <DialogTitle>Your new API key</DialogTitle>
              <DialogDescription>Copy it now and keep it somewhere safe. We only store a hash, so it can't be shown again.</DialogDescription>
            </DialogHeader>
            <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-warning">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              Treat this like a password. Never put it in front-end code or public repositories.
            </div>
            <div className="mt-3 flex gap-2">
              <label htmlFor="new-api-key" className="sr-only">API key</label>
              <input
                id="new-api-key"
                readOnly
                value={created.key}
                onFocus={(event) => event.currentTarget.select()}
                className="h-9 min-w-0 flex-1 rounded-md border border-input bg-background/40 px-3 font-mono text-xs"
              />
              <CopyButton value={created.key} />
            </div>
            <DialogFooter>
              <DialogClose asChild><Button>I've saved it</Button></DialogClose>
            </DialogFooter>
          </>
        ) : (
          <form onSubmit={submit}>
            <DialogHeader>
              <DialogTitle>Create an API key</DialogTitle>
              <DialogDescription>Each key has its own rate limit, quota and usage.</DialogDescription>
            </DialogHeader>
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="key-name">Name</Label>
                <Input id="key-name" required maxLength={60} value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Production catalog sync" autoFocus />
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="key-rate">Requests per minute</Label>
                  <Input id="key-rate" type="number" min={1} max={maxRate} required value={rate} onChange={(event) => setRate(event.target.value)} />
                  <p className="text-xs text-muted-foreground">Up to {maxRate}.</p>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="key-quota">Monthly quota</Label>
                  <Input id="key-quota" type="number" min={1} value={quota} onChange={(event) => setQuota(event.target.value)} placeholder="Unlimited" />
                  <p className="text-xs text-muted-foreground">Leave empty for no cap.</p>
                </div>
              </div>
            </div>
            <DialogFooter>
              <DialogClose asChild><Button type="button" variant="outline">Cancel</Button></DialogClose>
              <Button type="submit" disabled={saving || !name.trim()}>{saving ? "Creating…" : "Create key"}</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

function KeyCard({ apiKey, onRevoke }: { apiKey: ApiKeySummary; onRevoke: (key: ApiKeySummary) => void }) {
  const quotaShare = apiKey.monthly_quota ? Math.min(apiKey.usage_this_month / apiKey.monthly_quota, 1) : null;
  return (
    <li className={cn("rounded-xl border p-4", apiKey.active ? "bg-background/40" : "opacity-60")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="truncate font-medium">{apiKey.name}</p>
            {apiKey.active ? <Badge variant="success">Active</Badge> : <Badge variant="destructive">Revoked</Badge>}
          </div>
          <p className="mt-1 font-mono text-xs text-muted-foreground">{apiKey.prefix}••••••••••••</p>
        </div>
        {apiKey.active && (
          <Button variant="ghost" size="sm" onClick={() => onRevoke(apiKey)} aria-label={`Revoke ${apiKey.name}`}>
            <Trash2 />Revoke
          </Button>
        )}
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
        <div><dt className="text-muted-foreground">Created</dt><dd>{shortDate(apiKey.created_at)}</dd></div>
        <div><dt className="text-muted-foreground">Last used</dt><dd>{relativeTime(apiKey.last_used_at)}</dd></div>
        <div><dt className="text-muted-foreground">Rate limit</dt><dd>{apiKey.rate_limit_per_minute}/min</dd></div>
        <div>
          <dt className="text-muted-foreground">This month</dt>
          <dd>
            {formatNumber(apiKey.usage_this_month)}
            {apiKey.monthly_quota ? ` / ${formatNumber(apiKey.monthly_quota)}` : " requests"}
          </dd>
        </div>
      </dl>
      {quotaShare !== null && (
        <div
          className="mt-3 h-1.5 rounded-full bg-muted"
          role="meter"
          aria-label="Monthly quota used"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(quotaShare * 100)}
        >
          <div className={cn("h-full rounded-full", quotaShare > 0.9 ? "bg-rose-400" : "bg-indigo-400")} style={{ width: `${quotaShare * 100}%` }} />
        </div>
      )}
      {apiKey.revoked_at && <p className="mt-2 text-xs text-muted-foreground">Revoked {shortDate(apiKey.revoked_at)}</p>}
    </li>
  );
}

const EXAMPLES = [
  {
    id: "me",
    title: "Check your key",
    description: "Returns the key's name, limits and usage this month.",
    code: `curl ${API_BASE}/me \\\n  -H "X-API-Key: $STYLE_MATRIX_KEY"`,
  },
  {
    id: "categorize",
    title: "Categorise a product image",
    description: "Garment category (52 classes), outfit slot and whether it's clothing, shoes or an accessory.",
    code: `curl -X POST ${API_BASE}/categorize \\\n  -H "X-API-Key: $STYLE_MATRIX_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '{"image_url": "https://cdn.example.com/products/123.jpg"}'`,
  },
  {
    id: "remove-background",
    title: "Remove the background",
    description: "Returns a PNG with a transparent background.",
    code: `curl -X POST ${API_BASE}/remove-background \\\n  -H "X-API-Key: $STYLE_MATRIX_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '{"image_url": "https://cdn.example.com/products/123.jpg"}' \\\n  --output cutout.png`,
  },
  {
    id: "compatibility",
    title: "Score an outfit",
    description: "2 to 6 item images; returns an overall 0-1 score, a verdict and a score per pair.",
    code: `curl -X POST ${API_BASE}/compatibility \\\n  -H "X-API-Key: $STYLE_MATRIX_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '{"image_urls": ["https://cdn.example.com/top.jpg", "https://cdn.example.com/jeans.jpg"]}'`,
  },
];

function Docs() {
  const [active, setActive] = useState(EXAMPLES[0].id);
  const example = EXAMPLES.find((entry) => entry.id === active) ?? EXAMPLES[0];
  return (
    <Section
      title="Quick start"
      description={<>Send your key in the <code className="rounded bg-muted px-1 py-0.5 text-xs">X-API-Key</code> header. Images must be public https URLs.</>}
      action={
        <Button asChild variant="outline" size="sm">
          <a href={`${BACKEND_URL}/docs#/B2B%20API%20v1`} target="_blank" rel="noreferrer"><BookOpen />API reference</a>
        </Button>
      }
    >
      <div role="tablist" aria-label="Examples" className="mb-3 flex gap-1 overflow-x-auto">
        {EXAMPLES.map((entry) => (
          <button
            key={entry.id}
            role="tab"
            type="button"
            id={`example-tab-${entry.id}`}
            aria-selected={entry.id === active}
            aria-controls={`example-panel-${entry.id}`}
            onClick={() => setActive(entry.id)}
            className={cn(
              "shrink-0 rounded-lg px-3 py-1.5 text-sm transition-colors",
              entry.id === active ? "bg-primary/20 text-brand-soft" : "text-muted-foreground hover:bg-muted",
            )}
          >
            {entry.title}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`example-panel-${example.id}`} aria-labelledby={`example-tab-${example.id}`}>
        <p className="mb-2 text-sm text-muted-foreground">{example.description}</p>
        <div className="relative">
          <pre className="overflow-x-auto rounded-xl border bg-black/40 p-4 pr-24 font-mono text-xs leading-relaxed text-zinc-200"><code>{example.code}</code></pre>
          <CopyButton value={example.code} className="absolute right-2 top-2" size="xs" variant="secondary" />
        </div>
      </div>
      <ul className="mt-4 grid gap-2 text-xs text-muted-foreground sm:grid-cols-3">
        <li className="flex gap-2"><ShieldCheck className="size-4 shrink-0 text-success" />Keys are hashed at rest and shown once.</li>
        <li className="flex gap-2"><Gauge className="size-4 shrink-0 text-brand" />429 when over the per-minute limit or monthly quota.</li>
        <li className="flex gap-2"><Activity className="size-4 shrink-0 text-warning" />Every call is metered, including failures.</li>
      </ul>
    </Section>
  );
}

export default function Developers() {
  const { data: features } = useFeatures();
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const { data, setData, error, reload } = useResource<DeveloperData>("/moat/developer");
  const usage = useResource<DeveloperUsage>("/moat/developer/usage?days=30");
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<ApiKeySummary | null>(null);
  const [busy, setBusy] = useState(false);

  if (!isFeatureEnabled(features, "b2b_api")) {
    return <EmptyState icon={CodeXml} title="The API is turned off" description="This feature isn't available right now." />;
  }

  const header = (
    <PageHeader title="Developers" description="Use Style Matrix's garment models in your own catalogue and apps.">
      {data && (
        <Button onClick={() => setCreating(true)} disabled={data.keys.filter((key) => key.active).length >= data.limits.max_active_keys}>
          <Plus />New key
        </Button>
      )}
    </PageHeader>
  );

  if (error) {
    return (
      <div>
        {header}
        <EmptyState icon={CodeXml} title="Couldn't load your developer settings" description={errorMessage(error, "Please try again in a moment.")}>
          <Button onClick={reload}>Try again</Button>
        </EmptyState>
      </div>
    );
  }
  if (!data) {
    return (
      <div>
        {header}
        <SkeletonBlocks count={3} className="lg:grid-cols-3" />
      </div>
    );
  }

  const revoke = async () => {
    if (!revoking) return;
    const target = revoking;
    setBusy(true);
    const previous = data.keys;
    setData({ ...data, keys: data.keys.map((key) => (key.id === target.id ? { ...key, active: false, revoked_at: new Date().toISOString() } : key)) });
    try {
      const updated = await apiJson<ApiKeySummary>(`/moat/developer/keys/${target.id}`, "DELETE");
      setData((current) => (current ? { ...current, keys: current.keys.map((key) => (key.id === updated.id ? updated : key)) } : current));
      showToast(`Revoked "${target.name}". Calls with it now fail.`);
      setRevoking(null);
    } catch (caught) {
      setData((current) => (current ? { ...current, keys: previous } : current));
      showToast(errorMessage(caught, "Couldn't revoke the key."), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  const activeKeys = data.keys.filter((key) => key.active);
  const usageData = usage.data;
  const errorRate = usageData && usageData.total_requests ? usageData.total_errors / usageData.total_requests : 0;
  const avgMs = usageData && usageData.endpoints.length
    ? Math.round(usageData.endpoints.reduce((sum, entry) => sum + entry.average_ms * entry.requests, 0) /
        Math.max(usageData.endpoints.reduce((sum, entry) => sum + entry.requests, 0), 1))
    : 0;
  const keyNames = new Map(data.keys.map((key) => [key.id, key.name]));

  return (
    <div className="space-y-5">
      {header}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile icon={KeyRound} label="Active keys" value={`${activeKeys.length}/${data.limits.max_active_keys}`} />
        <StatTile icon={Activity} label="Requests, 30 days" value={usageData ? formatNumber(usageData.total_requests) : "—"} accent="emerald" />
        <StatTile icon={AlertTriangle} label="Error rate" value={usageData ? formatPercent(errorRate, 1) : "—"} accent="rose" />
        <StatTile icon={Timer} label="Avg latency" value={usageData ? `${avgMs} ms` : "—"} accent="amber" />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <OrganizationCard
            key={data.organization?.id ?? "none"}
            organization={data.organization}
            onSaved={(organization) => setData((current) => (current ? { ...current, organization } : current))}
          />
          <Section title="API keys" description={`Base URL ${API_BASE}`}>
            {data.keys.length === 0 ? (
              <EmptyState icon={KeyRound} title="No keys yet" description="Create a key to start calling the API.">
                <Button onClick={() => setCreating(true)}><Plus />Create your first key</Button>
              </EmptyState>
            ) : (
              <ul className="space-y-3">
                {data.keys.map((key) => <KeyCard key={key.id} apiKey={key} onRevoke={setRevoking} />)}
              </ul>
            )}
          </Section>
        </div>

        <Section title="Usage" description="Last 30 days, all keys.">
          {usage.error ? (
            <div className="text-sm text-muted-foreground">
              Couldn't load usage. <Button variant="link" className="h-auto p-0" onClick={usage.reload}>Retry</Button>
            </div>
          ) : !usageData ? (
            <div className="h-48 rounded-xl skeleton" aria-busy="true" aria-label="Loading usage" />
          ) : usageData.total_requests === 0 ? (
            <EmptyState icon={Activity} title="No calls yet" description="Usage shows up here a moment after your first request." />
          ) : (
            <div className="space-y-5">
              <UsageChart daily={usageData.daily} ariaLabel={`API requests per day over the last ${usageData.days} days, ${usageData.total_requests} in total`} />
              <div className="overflow-x-auto">
                <table className="w-full min-w-[26rem] text-sm">
                  <caption className="sr-only">Requests by endpoint</caption>
                  <thead>
                    <tr className="text-left text-xs text-muted-foreground">
                      <th scope="col" className="pb-2 pr-3 font-medium">Endpoint</th>
                      <th scope="col" className="pb-2 pr-3 font-medium text-right">Requests</th>
                      <th scope="col" className="pb-2 pr-3 font-medium text-right">Errors</th>
                      <th scope="col" className="pb-2 font-medium text-right">Avg ms</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usageData.endpoints.map((entry) => (
                      <tr key={entry.endpoint} className="border-t border-border/60">
                        <th scope="row" className="py-2 pr-3 text-left font-mono text-xs font-normal">{entry.endpoint.replace("/api/b2b/v1", "")}</th>
                        <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(entry.requests)}</td>
                        <td className={cn("py-2 pr-3 text-right tabular-nums", entry.errors > 0 && "text-highlight")}>{formatNumber(entry.errors)}</td>
                        <td className="py-2 text-right tabular-nums">{entry.average_ms}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {usageData.by_key.length > 1 && (
                <div>
                  <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">By key</h4>
                  <ul className="space-y-1 text-sm">
                    {usageData.by_key.map((entry) => (
                      <li key={entry.key_id} className="flex justify-between gap-3">
                        <span className="truncate">{keyNames.get(entry.key_id) ?? `Key ${entry.key_id}`}</span>
                        <span className="tabular-nums text-muted-foreground">{formatNumber(entry.requests)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </Section>
      </div>

      <Docs />

      <CreateKeyDialog
        open={creating}
        onOpenChange={setCreating}
        maxRate={data.limits.max_rate_limit_per_minute}
        onCreated={(key) => {
          // eslint-disable-next-line @typescript-eslint/no-unused-vars
          const { key: _secret, ...summary } = key;
          setData((current) => (current ? { ...current, keys: [summary, ...current.keys] } : current));
          reload();
        }}
      />

      <Dialog open={revoking !== null} onOpenChange={(open) => { if (!open) setRevoking(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Revoke "{revoking?.name}"?</DialogTitle>
            <DialogDescription>Apps using this key will get 401 errors straight away. This can't be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild><Button variant="outline">Cancel</Button></DialogClose>
            <Button variant="destructive" onClick={revoke} disabled={busy}>Revoke key</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
