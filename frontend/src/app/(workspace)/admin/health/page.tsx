import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";
import {
  SystemHealthWorkspace,
} from "@/components/health/system-health-workspace";

export default function SystemHealthPage() {
  return (
    <>
      <PageHeader
        title="System Health"
        description="Inspect platform availability, dependency readiness, and live health check diagnostics."
      />

      <PageContent>
        <SystemHealthWorkspace />
      </PageContent>
    </>
  );
}
