import type { Metadata } from "next";
import { Suspense } from "react";

import { InvestigationsListClient } from "@/components/investigations-list-client";
import { PanelLoadingState } from "@/components/loading-indicator";
import { LOADING_MESSAGES } from "@/lib/loading-messages";

export const metadata: Metadata = {
  title: "Investigations",
};

export default function InvestigationsPage() {
  return (
    <Suspense fallback={<PanelLoadingState messages={LOADING_MESSAGES.investigationCreate} />}>
      <InvestigationsListClient />
    </Suspense>
  );
}
