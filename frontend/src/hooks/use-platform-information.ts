"use client";

import { useQuery } from "@tanstack/react-query";

import { getLiveness } from "@/lib/api/health";
import { runHealthProbe } from "@/lib/health/health-observation";

import {
  derivePlatformInformation,
} from "@/lib/settings/platform-information";

/**
 * Verify public platform metadata on demand.
 *
 * Settings does not perform automatic health polling.
 * Detailed operational monitoring remains the responsibility
 * of the System Health workspace.
 */
export function usePlatformInformation() {
  const query = useQuery({
    queryKey: ["settings", "platform-information"],
    queryFn: ({ signal }) =>
      runHealthProbe(getLiveness, signal),

    enabled: false,
    retry: false,
    staleTime: 0,
    gcTime: 0,
    networkMode: "always",
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    refetchInterval: false,
  });

  const information = derivePlatformInformation(
    query.data,
    query.isFetching,
    query.isError,
  );

  async function checkConnection() {
    await query.refetch({
      cancelRefetch: false,
    });
  }

  return {
    information,
    isChecking: query.isFetching,
    checkConnection,
  };
}
