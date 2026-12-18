import * as Sentry from "@sentry/nextjs";

import { initSentry } from "./src/lib/observability/sentry";

initSentry();

export const onRouterTransitionStart = Sentry.captureRouterTransitionStart;
