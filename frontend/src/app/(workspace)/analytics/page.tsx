import { BarChart3 } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";

export default function AnalyticsPage() {
  return (
    <>
      <PageHeader
        title="Analytics"
        description="Understand retrieval performance, answer quality, and platform usage."
      />
      <PageContent className="flex-1 justify-center">
        <section className="mx-auto w-full max-w-lg rounded-xl border border-dashed p-8 text-center sm:p-10">
          <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
            <BarChart3 className="size-6 text-muted-foreground" />
          </div>
          <h2 className="mt-4 font-semibold">Evaluation and insights</h2>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">
            Retrieval metrics, evaluation results, latency, and usage
            visualizations will be populated from verified backend data.
          </p>
        </section>
      </PageContent>
    </>
  );
}
