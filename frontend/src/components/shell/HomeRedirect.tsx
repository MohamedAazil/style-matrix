import { PageLoading } from "@/components/ui/page-states";
import { isFeatureEnabled, useFeatures } from "@/lib/features";
import { Navigate } from "react-router-dom";

// The home screen is Today; without the daily feature it falls back to the wardrobe
export default function HomeRedirect() {
  const { data, loading } = useFeatures();
  if (loading) return <PageLoading />;
  return <Navigate to={isFeatureEnabled(data, "daily_push") ? "/today" : "/wardrobe"} replace />;
}
