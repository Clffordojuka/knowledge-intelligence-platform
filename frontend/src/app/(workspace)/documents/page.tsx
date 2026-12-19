import { FileText } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";

export default function DocumentsPage() {
  return (
    <>
      <PageHeader
        title="Knowledge Sources"
        description="Upload, organize, and manage the documents used by your knowledge base."
      />
      <PageContent className="flex-1 justify-center">
        <section className="mx-auto w-full max-w-lg rounded-xl border border-dashed p-8 text-center sm:p-10">
          <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
            <FileText className="size-6 text-muted-foreground" />
          </div>
          <h2 className="mt-4 font-semibold">Your knowledge sources</h2>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">
            Document listing, upload, processing status, and source management
            will appear here when connected to the KIP document API.
          </p>
        </section>
      </PageContent>
    </>
  );
}
