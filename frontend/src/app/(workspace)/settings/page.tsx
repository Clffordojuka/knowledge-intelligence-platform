import { Settings } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";

export default function SettingsPage() {
  return (
    <>
      <PageHeader
        title="Settings"
        description="Application preferences and knowledge-platform configuration."
      />
      <PageContent className="flex-1 justify-center">
        <section className="mx-auto w-full max-w-lg rounded-xl border border-dashed p-8 text-center sm:p-10">
          <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
            <Settings className="size-6 text-muted-foreground" />
          </div>
          <h2 className="mt-4 font-semibold">Workspace preferences</h2>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">
            Application preferences and configurable platform settings will
            be introduced as their requirements and backend support are defined.
          </p>
        </section>
      </PageContent>
    </>
  );
}
