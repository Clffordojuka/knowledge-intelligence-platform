"use client";

import { useRef } from "react";
import { useQuery } from "@tanstack/react-query";

import { useWorkspacePreferences } from "@/hooks/use-workspace-preferences";

import {
  getLiveness,
  getReadiness,
} from "@/lib/api/health";

import {
  deriveDependencyStatus,
  deriveLivenessStatus,
  deriveReadinessStatus,
  HEALTH_REFRESH_INTERVAL_MS,
  runHealthProbe,
} from "@/lib/health/health-observation";

export function useSystemHealth() {
  const {
    preferences,
    setHealthAutoRefresh: setAutoRefresh,
  } = useWorkspacePreferences();

  const autoRefresh = preferences.healthAutoRefresh;

  const manualRefreshActive = useRef(false);

  const queryPolicy = {
    retry: false,
    staleTime: 0,
    gcTime: 0,
    networkMode: "always",
    refetchOnMount: "always",
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    refetchInterval: autoRefresh
      ? HEALTH_REFRESH_INTERVAL_MS
      : false,
    refetchIntervalInBackground: false,
  } as const;

  const livenessQuery = useQuery({
    ...queryPolicy,
    queryKey: ["system-health", "liveness"],
    queryFn: ({ signal }) =>
      runHealthProbe(getLiveness, signal),
  });

  const readinessQuery = useQuery({
    ...queryPolicy,
    queryKey: ["system-health", "readiness"],
    queryFn: ({ signal }) =>
      runHealthProbe(getReadiness, signal),
  });

  const liveness = livenessQuery.isError
    ? undefined
    : livenessQuery.data;

  const readiness = readinessQuery.isError
    ? undefined
    : readinessQuery.data;

  const isChecking =
    livenessQuery.isFetching ||
    readinessQuery.isFetching;

  const livenessStatus =
    livenessQuery.isError && !livenessQuery.isFetching
      ? "unknown"
      : deriveLivenessStatus(
          liveness,
          livenessQuery.isFetching,
        );

  const readinessStatus =
    readinessQuery.isError && !readinessQuery.isFetching
      ? "unknown"
      : deriveReadinessStatus(
          readiness,
          readinessQuery.isFetching,
        );

  const postgresStatus =
    readinessQuery.isError && !readinessQuery.isFetching
      ? "unknown"
      : deriveDependencyStatus(
          readiness,
          "postgres",
          readinessQuery.isFetching,
        );

  const qdrantStatus =
    readinessQuery.isError && !readinessQuery.isFetching
      ? "unknown"
      : deriveDependencyStatus(
          readiness,
          "qdrant",
          readinessQuery.isFetching,
        );

  async function refreshAll() {
    if (
      manualRefreshActive.current ||
      isChecking
    ) {
      return;
    }

    manualRefreshActive.current = true;

    try {
      await Promise.allSettled([
        livenessQuery.refetch({
          cancelRefetch: false,
        }),
        readinessQuery.refetch({
          cancelRefetch: false,
        }),
      ]);
    } finally {
      manualRefreshActive.current = false;
    }
  }

  return {
    liveness,
    readiness,
    livenessStatus,
    readinessStatus,
    postgresStatus,
    qdrantStatus,
    livenessChecking: livenessQuery.isFetching,
    readinessChecking: readinessQuery.isFetching,
    livenessQueryError: livenessQuery.isError,
    readinessQueryError: readinessQuery.isError,
    isChecking,
    autoRefresh,
    setAutoRefresh,
    refreshAll,
  };
}
