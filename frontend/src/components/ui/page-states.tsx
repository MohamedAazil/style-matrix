import { cn } from "@/lib/utils"
import type { LucideIcon } from "lucide-react"
import type { ReactNode } from "react"

// Title row shared by every page: title, one-line description and actions on the right
export function PageHeader({ title, description, eyebrow, children, className }: {
  title: string
  description?: string
  eyebrow?: ReactNode
  children?: ReactNode
  className?: string
}) {
  return (
    <header className={cn("mb-6 flex flex-wrap items-end justify-between gap-x-4 gap-y-3 md:mb-8", className)}>
      <div className="min-w-0 max-w-2xl">
        {eyebrow && <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-brand">{eyebrow}</div>}
        <h2 className="text-2xl font-semibold tracking-tight md:text-[1.75rem] md:leading-9">{title}</h2>
        {description && <p className="mt-1.5 text-sm text-muted-foreground md:text-[0.9375rem]">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cn("skeleton rounded-md", className)} />
}

export function SkeletonGrid({ count = 8 }: { count?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading" className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-4">
      {Array.from({ length: count }, (_, index) => (
        <div key={index} className="rounded-2xl border bg-card overflow-hidden">
          <Skeleton className="aspect-square rounded-none" />
          <div className="space-y-2 p-3">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-3 w-1/3" />
          </div>
        </div>
      ))}
    </div>
  )
}

export function EmptyState({ icon: Icon, title, description, children, className }: {
  icon: LucideIcon
  title: string
  description?: string
  children?: ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex flex-col items-center text-center rounded-2xl border border-dashed bg-card/40 py-14 px-6", className)}>
      <div className="mb-4 grid size-12 place-items-center rounded-2xl bg-primary/10 text-brand ring-1 ring-primary/15">
        <Icon className="size-6" />
      </div>
      <p className="font-semibold">{title}</p>
      {description && <p className="text-sm text-muted-foreground mt-1 max-w-sm">{description}</p>}
      {children && <div className="mt-5 flex flex-wrap justify-center gap-2">{children}</div>}
    </div>
  )
}

// Route-level fallback: the outline of a typical page instead of a spinner
export function PageLoading() {
  return (
    <div aria-busy="true" aria-label="Loading" className="max-w-5xl">
      <div className="mb-8 space-y-2">
        <Skeleton className="h-8 w-56" />
        <Skeleton className="h-4 w-80 max-w-full" />
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        <Skeleton className="h-40 rounded-2xl md:col-span-2" />
        <Skeleton className="h-40 rounded-2xl" />
      </div>
      <div className="mt-4 grid grid-cols-2 gap-4 md:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="aspect-square rounded-2xl" />
        ))}
      </div>
    </div>
  )
}
