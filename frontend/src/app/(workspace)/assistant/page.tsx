import {
  AssistantWorkspace,
} from "@/components/assistant/assistant-workspace";

import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";

export default function AssistantPage() {
  return (
    <>
      <PageHeader
        title="AI Assistant"
        description="Ask questions across your knowledge base and examine the evidence behind every answer."
      />

      <PageContent className="min-w-0 flex-1">
        <AssistantWorkspace />
      </PageContent>
    </>
  );
}
