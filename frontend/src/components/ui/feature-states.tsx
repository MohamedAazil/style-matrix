import type { LucideIcon } from "lucide-react"
import { FlaskConical } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { EmptyState, PageHeader } from "@/components/ui/page-states"
import { featureMode, useFeatures, type FeatureName } from "@/lib/features"

// Marks anything running on a mock provider, so nobody mistakes the demo for the real thing
export function DemoBadge({ label = "Demo mode", title }: { label?: string; title?: string }) {
  return (
    <Badge variant="warning" title={title ?? "Runs on demo data. No real accounts or payments are involved."}>
      <FlaskConical />
      {label}
    </Badge>
  )
}

// Shows DemoBadge only while the feature's provider is the mock
export function FeatureDemoBadge({ feature }: { feature: FeatureName }) {
  const { data } = useFeatures()
  return featureMode(data, feature) === "demo" ? <DemoBadge /> : null
}

// Placeholder body for a screen that is still being built
export function ComingSoon({ title, description, icon, feature }: {
  title: string
  description: string
  icon: LucideIcon
  feature?: FeatureName
}) {
  return (
    <div>
      <PageHeader title={title} description={description}>
        {feature && <FeatureDemoBadge feature={feature} />}
      </PageHeader>
      <EmptyState icon={icon} title="Coming soon" description="This screen is on its way." />
    </div>
  )
}
