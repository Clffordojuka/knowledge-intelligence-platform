import { BrainCircuit } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";

export default function AssistantPage() {
  return (
    <>
      <PageHeader
        title="AI Assistant"
        description="Ask questions across your knowledge base and examine the evidence behind every answer."
      />
      <PageContent className="flex-1 justify-center">
        <section className="mx-auto w-full max-w-lg rounded-xl border border-dashed p-8 text-center sm:p-10">
          <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
            <BrainCircuit className="size-6 text-muted-foreground" />
          </div>
          <h2 className="mt-4 font-semibold">Evidence-first question answering</h2>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">
            The conversation interface, retrieval integration, answer
            citations, and source inspection will be implemented against the
            existing FastAPI question-answering API.
          </p>
        </section>
      </PageContent>
    </>
  );
}
