// What FastAPI returns in "detail" for plan limits (HTTP 402)
export interface UpgradeDetail {
  code: "limit_reached" | "pro_required";
  message: string;
  metric?: string;
  limit?: number;
  used?: number;
  plan?: string;
}

// Fired on window for every 402, so the upgrade prompt can open from anywhere
export const UPGRADE_EVENT = "sm:upgrade-required";

export class ApiError extends Error {
  status: number;
  // FastAPI's "detail": a string, or an object such as UpgradeDetail
  detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }

  get upgrade(): UpgradeDetail | null {
    if (this.status !== 402 || typeof this.detail !== "object" || this.detail === null) return null;
    return this.detail as UpgradeDetail;
  }
}

export async function errorFromResponse(response: Response): Promise<ApiError> {
  let detail: unknown = null;
  try {
    const body = await response.json();
    detail = body?.detail ?? body;
  } catch {
    // Not JSON; the status is all there is
  }
  return new ApiError(response.status, detail);
}

// A short message for a toast
export function errorMessage(error: unknown, fallback = "Something went wrong. Please try again."): string {
  if (error instanceof ApiError) {
    if (typeof error.detail === "string") return error.detail;
    const upgrade = error.upgrade;
    if (upgrade) return upgrade.message;
  }
  return fallback;
}
