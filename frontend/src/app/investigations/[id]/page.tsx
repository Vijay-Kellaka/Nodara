import type { Metadata } from "next";

import { InvestigationWorkspace } from "@/components/investigation-workspace";

export const metadata: Metadata = {
  title: "Investigation Workspace",
};

export default async function InvestigationDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <InvestigationWorkspace investigationId={decodeURIComponent(id)} />;
}
