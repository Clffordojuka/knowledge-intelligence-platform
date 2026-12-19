import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

type PageContentProps = {
  children: ReactNode;
  className?: string;
};

export function PageContent({
  children,
  className,
}: PageContentProps) {
  return (
    <div
      className={cn(
        "mx-auto flex w-full max-w-screen-2xl flex-col gap-8 px-4 py-6 sm:px-6 sm:py-8 lg:px-8",
        className,
      )}
    >
      {children}
    </div>
  );
}
