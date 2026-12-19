import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BarChart3,
  BrainCircuit,
  FileText,
  ShieldCheck,
} from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";

const workspaces = [
  {
    title: "Knowledge Sources",
    description:
      "Upload, organize, and manage the documents that power your knowledge base.",
    href: "/documents",
    icon: FileText,
    label: "Document management",
  },
  {
    title: "AI Assistant",
    description:
      "Ask questions across your knowledge sources and inspect the evidence behind responses.",
    href: "/assistant",
    icon: BrainCircuit,
    label: "Evidence-first retrieval",
  },
  {
    title: "Analytics",
    description:
      "Explore retrieval performance, answer-quality evaluations, and platform usage.",
    href: "/analytics",
    icon: BarChart3,
    label: "Evaluation and insights",
  },
];

const administration = [
  {
    title: "System Health",
    description: "Inspect service readiness and infrastructure health.",
    href: "/admin/health",
    icon: Activity,
  },
  {
    title: "Settings",
    description: "Manage application preferences and configuration.",
    href: "/settings",
    icon: ShieldCheck,
  },
];

export default function HomePage() {
  return (
    <>
      <PageHeader
        title="Workspace overview"
        description="Your central workspace for managing organizational knowledge and discovering evidence-backed answers."
      />

      <PageContent className="flex-1 gap-10">
        <section className="max-w-3xl space-y-3">
          <div className="flex size-11 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <BrainCircuit className="size-6" />
          </div>

          <h2 className="text-xl font-semibold tracking-tight">
            Turn organizational knowledge into intelligence.
          </h2>

          <p className="text-sm leading-6 text-muted-foreground">
            KIP brings document management, hybrid search, and evidence-first
            AI question answering into one workspace. Start by managing your
            knowledge sources or asking a question about your indexed content.
          </p>
        </section>

        <section className="space-y-4">
          <div className="space-y-1">
            <h2 className="text-base font-semibold">Workspace</h2>
            <p className="text-sm text-muted-foreground">
              Access the core capabilities of your knowledge platform.
            </p>
          </div>

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {workspaces.map((item) => {
              const Icon = item.icon;

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className="group flex min-h-52 flex-col rounded-xl border bg-card p-5 transition-colors hover:border-primary/40 hover:bg-accent/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex size-10 items-center justify-center rounded-lg bg-muted text-foreground">
                      <Icon className="size-5" />
                    </div>
                    <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-1 group-hover:text-foreground" />
                  </div>

                  <div className="mt-6 space-y-2">
                    <h3 className="font-semibold">{item.title}</h3>
                    <p className="text-sm leading-5 text-muted-foreground">
                      {item.description}
                    </p>
                  </div>

                  <span className="mt-auto pt-4 text-xs font-medium text-muted-foreground">
                    {item.label}
                  </span>
                </Link>
              );
            })}
          </div>
        </section>

        <section className="space-y-4">
          <div className="space-y-1">
            <h2 className="text-base font-semibold">Administration</h2>
            <p className="text-sm text-muted-foreground">
              Platform operations and application preferences.
            </p>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {administration.map((item) => {
              const Icon = item.icon;

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className="group flex items-center gap-4 rounded-xl border bg-card p-4 transition-colors hover:border-primary/40 hover:bg-accent/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted">
                    <Icon className="size-5" />
                  </div>

                  <div className="min-w-0 flex-1 space-y-1">
                    <h3 className="text-sm font-semibold">{item.title}</h3>
                    <p className="text-sm text-muted-foreground">
                      {item.description}
                    </p>
                  </div>

                  <ArrowRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-1" />
                </Link>
              );
            })}
          </div>
        </section>

        <footer className="mt-auto border-t pt-5">
          <p className="text-xs text-muted-foreground">
            Knowledge Intelligence Platform · Evidence before answers.
          </p>
        </footer>
      </PageContent>
    </>
  );
}
