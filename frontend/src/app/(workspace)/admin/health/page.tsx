import { Activity } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";

export default function SystemHealthPage() {
  return (
    <>
      <PageHeader
        title="System Health"
        description="Inspect the readiness and operational status of KIP services."
      />
      <PageContent className="flex-1 justify-center">
        <section className="mx-auto w-full max-w-lg rounded-xl border border-dashed p-8 text-center sm:p-10">
          <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
            <Activity className="size-6 text-muted-foreground" />
          </div>
          <h2 className="mt-4 font-semibold">Service monitoring</h2>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">
            PostgreSQL, Qdrant, API readiness, and service diagnostics will be
            displayed here using live backend health endpoints.
          </p>
        </section>
      </PageContent>
    </>
  );
}
