import type {
  HealthObservation,
  LivenessResponse,
} from "../api/contracts/health";

/**
 * Only the application gateway namespace is exposed.
 * The configured backend origin remains server-side.
 */
export const PLATFORM_GATEWAY = "/api/kip";

type PlatformProbe =
  | {
      state: "observed";
      observation: HealthObservation<LivenessResponse>;
    }
  | {
      state: "failed";
    };

export type PlatformInformation =
  | { state: "not_checked" }
  | { state: "checking" }
  | {
      state: "verified";
      service: string;
      environment: string;
      checkedAt: string;
    }
  | { state: "unavailable" };

/**
 * Project validated health observations into the minimal
 * metadata required by the Settings workspace.
 */
export function derivePlatformInformation(
  probe: PlatformProbe | undefined,
  isChecking: boolean,
  hasQueryError = false,
): PlatformInformation {
  if (isChecking) {
    return { state: "checking" };
  }

  if (hasQueryError || probe?.state === "failed") {
    return { state: "unavailable" };
  }

  if (!probe) {
    return { state: "not_checked" };
  }

  const { observation } = probe;

  return {
    state: "verified",
    service: observation.data.service,
    environment: observation.data.environment,
    checkedAt: observation.checkedAt,
  };
}
