export function shortenHex(value: string, head = 6, tail = 4): string {
  if (value.length <= head + tail + 3) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function formatBlockNumber(block: number | string): string {
  if (typeof block === "number") {
    return formatNumber(block);
  }
  if (/^0x[0-9a-fA-F]+$/.test(block)) {
    try {
      return BigInt(block).toLocaleString("en-US");
    } catch {
      return block;
    }
  }
  if (/^\d+$/.test(block)) {
    try {
      return BigInt(block).toLocaleString("en-US");
    } catch {
      return block;
    }
  }
  return block;
}

export function formatDecimalCompact(value: string | null | undefined, maxDecimals = 6): string {
  if (value === null || value === undefined || value === "") return "—";
  const trimmed = value.trim();
  if (!/^-?\d+(\.\d+)?$/.test(trimmed)) return trimmed;
  const negative = trimmed.startsWith("-");
  const unsigned = negative ? trimmed.slice(1) : trimmed;
  const [intPart = "0", fracPart = ""] = unsigned.split(".");
  const formattedInt = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  if (!fracPart) return `${negative ? "-" : ""}${formattedInt}`;
  const sliced = fracPart.slice(0, maxDecimals).replace(/0+$/, "");
  if (!sliced) return `${negative ? "-" : ""}${formattedInt}`;
  return `${negative ? "-" : ""}${formattedInt}.${sliced}`;
}

export function formatUtcTimestamp(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().replace("T", " ").slice(0, 19)} UTC`;
}

export function formatUtcDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toISOString().slice(0, 10);
}

export function formatLatency(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1) return "<1 ms";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatMetricKey(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatMetricValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return formatNumber(value);
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

export function baseScanAddressUrl(address: string): string {
  return `https://basescan.org/address/${encodeURIComponent(address)}`;
}

export function baseScanTxUrl(txHash: string): string {
  return `https://basescan.org/tx/${encodeURIComponent(txHash)}`;
}

export function baseScanBlockUrl(blockNumber: number | string): string {
  return `https://basescan.org/block/${encodeURIComponent(String(blockNumber))}`;
}

export function humanizeCategory(category: string): string {
  switch (category) {
    case "external":
      return "External ETH";
    case "internal":
      return "Internal ETH";
    case "erc20":
      return "ERC-20";
    case "erc721":
      return "ERC-721";
    case "erc1155":
      return "ERC-1155";
    default:
      return category.replace(/_/g, " ");
  }
}

export function humanizeRiskCategory(category: string): string {
  switch (category) {
    case "data_quality":
      return "Data Quality";
    case "contract_activity":
      return "Contract Activity";
    case "self_activity":
      return "Self Activity";
    case "velocity":
      return "Velocity";
    case "concentration":
      return "Concentration";
    case "flow_pattern":
      return "Flow Pattern";
    default:
      return category.replace(/_/g, " ");
  }
}
