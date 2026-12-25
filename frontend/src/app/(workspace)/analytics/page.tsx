import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";
import { AnalyticsWorkspace } from "@/components/analytics/analytics-workspace";

export default function AnalyticsPage() {
  return (
    <>
      <PageHeader
        title="Analytics"
        description="Explore historical answer quality evaluations, retrieval performance, and evidence coverage."
      />

      <PageContent>
        <AnalyticsWorkspace />
      </PageContent>
    </>
  );
}
