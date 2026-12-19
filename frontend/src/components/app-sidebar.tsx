"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BrainCircuit,
  FileText,
  LayoutDashboard,
  Settings,
  ShieldCheck,
} from "lucide-react";

import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarSeparator,
  useSidebar,
} from "@/components/ui/sidebar";

const workspaceNavigation = [
  {
    title: "Documents",
    href: "/documents",
    icon: FileText,
  },
  {
    title: "AI Assistant",
    href: "/assistant",
    icon: BrainCircuit,
  },
  {
    title: "Analytics",
    href: "/analytics",
    icon: LayoutDashboard,
  },
];

const administrationNavigation = [
  {
    title: "System Health",
    href: "/admin/health",
    icon: Activity,
  },
  {
    title: "Settings",
    href: "/settings",
    icon: Settings,
  },
];

function isRouteActive(pathname: string, href: string) {
  return (
    pathname === href ||
    (href !== "/" && pathname.startsWith(`${href}/`))
  );
}

export function AppSidebar() {
  const pathname = usePathname();
  const { isMobile, setOpenMobile } = useSidebar();

  function handleNavigation() {
    if (isMobile) {
      setOpenMobile(false);
    }
  }

  return (
    <Sidebar collapsible="icon" variant="inset">
      <SidebarHeader className="min-h-20 justify-center px-2 py-3">
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              render={
                <Link
                  href="/"
                  onNavigate={handleNavigation}
                  aria-label="Knowledge Intelligence Platform overview"
                  aria-current={pathname === "/" ? "page" : undefined}
                />
              }
              size="lg"
              isActive={pathname === "/"}
              tooltip="Knowledge Intelligence Platform"
              className="h-auto min-h-14"
            >
              <div className="flex aspect-square size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                <BrainCircuit className="size-5" />
              </div>

              <div className="min-w-0 flex-1 text-left group-data-[collapsible=icon]:hidden">
                <div className="text-base font-semibold leading-tight tracking-tight">
                  KIP
                </div>

                <div className="mt-0.5 whitespace-normal text-[11px] leading-tight text-muted-foreground">
                  Knowledge Intelligence
                  <br />
                  Platform
                </div>
              </div>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarSeparator />

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Workspace</SidebarGroupLabel>

          <SidebarMenu>
            {workspaceNavigation.map((item) => {
              const Icon = item.icon;
              const active = isRouteActive(pathname, item.href);

              return (
                <SidebarMenuItem key={item.href}>
                  <SidebarMenuButton
                    render={
                      <Link
                        href={item.href}
                        onNavigate={handleNavigation}
                        aria-current={active ? "page" : undefined}
                        aria-label={item.title}
                      />
                    }
                    isActive={active}
                    tooltip={item.title}
                  >
                    <Icon aria-hidden="true" />
                    <span>{item.title}</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              );
            })}
          </SidebarMenu>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel>Administration</SidebarGroupLabel>

          <SidebarMenu>
            {administrationNavigation.map((item) => {
              const Icon = item.icon;
              const active = isRouteActive(pathname, item.href);

              return (
                <SidebarMenuItem key={item.href}>
                  <SidebarMenuButton
                    render={
                      <Link
                        href={item.href}
                        onNavigate={handleNavigation}
                        aria-current={active ? "page" : undefined}
                        aria-label={item.title}
                      />
                    }
                    isActive={active}
                    tooltip={item.title}
                  >
                    <Icon aria-hidden="true" />
                    <span>{item.title}</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              );
            })}
          </SidebarMenu>
        </SidebarGroup>
      </SidebarContent>

      <SidebarSeparator />

      <SidebarFooter className="p-2">
        <div className="flex items-center gap-2 px-2 py-2 text-xs text-muted-foreground group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:px-0">
          <ShieldCheck className="size-4 shrink-0" />

          <span className="truncate group-data-[collapsible=icon]:hidden">
            Knowledge workspace
          </span>
        </div>
      </SidebarFooter>
    </Sidebar>
  );
}
