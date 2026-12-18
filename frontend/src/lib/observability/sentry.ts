import type { ErrorEvent, EventHint } from "@sentry/nextjs";

const sensitiveKey = /^(authorization|cookie|cookies|password|password_hash|refresh_token|access_token|token|secret|secret_key|email|username|ip_address|remote_addr)$/i;

function scrub(value: unknown, key?: string): unknown {
  if (key && sensitiveKey.test(key)) return "<redacted>";
  if (typeof value === "string") {
    return value
      .replace(/\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+/gi, "$1 <redacted>")
      .replace(/\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/g, "<redacted-jwt>")
      .replace(/([?&](?:token|access_token|refresh_token|password|secret|X-Amz-Signature)=)[^&\s]+/gi, "$1<redacted>")
      .replace(/\b([A-Za-z0-9._%+-])[^\s@]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b/g, "$1***@$2");
  }
  if (Array.isArray(value)) return value.map((item) => scrub(item));
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value).flatMap(([name, item]) =>
        /^(vars|local_variables)$/i.test(name) ? [] : [[name, scrub(item, name)]]
      )
    );
  }
  return value;
}

export function scrubSentryEvent(event: ErrorEvent, hint: EventHint): ErrorEvent | null {
  void hint;
  const safeEvent = event as ErrorEvent & {
    request?: Record<string, unknown>;
    breadcrumbs?: unknown;
  };
  const request = safeEvent.request;
  if (request) {
    delete request.data;
    delete request.cookies;
    delete request.env;
    delete request.headers;
    if (typeof request.url === "string") {
      try {
        const url = new URL(request.url);
        request.url = `${url.origin}${url.pathname}`;
      } catch {
        request.url = "<redacted-url>";
      }
    }
  }
  delete safeEvent.breadcrumbs;
  delete safeEvent.user;
  return scrub(safeEvent) as ErrorEvent;
}

export function initSentry(): void {
  const dsn = process.env.NEXT_PUBLIC_SENTRY_DSN?.trim();
  if (process.env.NEXT_PUBLIC_ERROR_TRACKING_ENABLED !== "true" || !dsn) return;

  // Loaded dynamically only when enabled so local and test runs make no SDK calls.
  void import("@sentry/nextjs").then((Sentry) => {
    Sentry.init({
      dsn,
      environment: process.env.NEXT_PUBLIC_APP_ENV ?? process.env.NODE_ENV,
      release: process.env.NEXT_PUBLIC_APP_VERSION ?? process.env.npm_package_version,
      sendDefaultPii: false,
      includeLocalVariables: false,
      maxBreadcrumbs: 0,
      tracesSampleRate: 0,
      beforeSend: scrubSentryEvent,
    });
  });
}
