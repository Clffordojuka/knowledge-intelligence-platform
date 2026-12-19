"use client";

import { usePathname } from "next/navigation";
import { ChevronRight } from "lucide-react";

import { ThemeSwitcher } from "@/components/theme-switcher";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { Separator } from "@/components/ui/separator";

const routes = [
  { href: "/", label: "Overview" },
  { href: "/documents", label: "Documents" },
  { href: "/assistant", label: "AI Assistant" },
  { href: "/analytics", label: "Analytics" },
  { href: "/admin/health", label: "System Health" },
  { href: "/settings", label: "Settings" },
];

function getPageTitle(pathname: string) {
  const route = routes
    .filter(
      (item) =>
        pathname === item.href ||
        (item.href !== "/" && pathname.startsWith(`${item.href}/`)),
    )
    .sort((a, b) => b.href.length - a.href.length)[0];

  return route?.label ?? "Workspace";
}

export function AppHeader() {
  const pathname = usePathname();
  const pageTitle = getPageTitle(pathname);

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center gap-3 border-b bg-background px-4">
      <SidebarTrigger />

      <Separator orientation="vertical" className="h-5" />

      <div className="flex min-w-0 flex-1 items-center gap-2">
        <span className="hidden truncate text-sm text-muted-foreground sm:inline">
          Workspace
        </span>

        <ChevronRight
          aria-hidden="true"
          className="hidden size-3.5 shrink-0 text-muted-foreground sm:block"
        />

        <span className="truncate text-sm font-semibold">
          {pageTitle}
        </span>
      </div>

      <ThemeSwitcher />
    </header>
  );
}
