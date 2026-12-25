import type { Metadata } from "next";

import { WalletWorkspace } from "@/components/wallet-workspace";

export const metadata: Metadata = {
  title: "Wallet Intelligence",
};

export default async function WalletPage({
  params,
}: {
  params: Promise<{ address: string }>;
}) {
  const { address } = await params;
  return <WalletWorkspace address={decodeURIComponent(address)} />;
}
