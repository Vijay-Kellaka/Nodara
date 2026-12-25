export type SearchTarget =
  | { kind: "wallet"; value: string }
  | { kind: "shortened_address"; value: string; prefix: string; suffix: string }
  | { kind: "incomplete_hex"; value: string; reason: string }
  | { kind: "transaction"; value: string }
  | { kind: "block"; value: string }
  | { kind: "investigation"; value: string }
  | { kind: "invalid"; value: string; reason: string };

const EVM_ADDRESS_RE = /^0x[0-9a-fA-F]{40}$/;
const SHORTENED_ADDRESS_RE = /^(0x[0-9a-fA-F]{2,})\s*(?:…|\.\.\.)\s*([0-9a-fA-F]{2,})$/;
const HEX_ONLY_RE = /^0x[0-9a-fA-F]+$/;
const TX_HASH_RE = /^0x[0-9a-fA-F]{64}$/;
const BLOCK_NUMBER_RE = /^\d+$/;
const UUID_RE = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

export function isValidEvmAddress(input: string): boolean {
  return EVM_ADDRESS_RE.test(input.trim());
}

export function matchesShortenedAddress(
  candidateAddress: string,
  prefix: string,
  suffix: string
): boolean {
  const lower = candidateAddress.toLowerCase();
  return lower.startsWith(prefix.toLowerCase()) && lower.endsWith(suffix.toLowerCase());
}

export function classifySearchInput(raw: string): SearchTarget {
  const value = raw.trim();
  if (!value) {
    return {
      kind: "invalid",
      value,
      reason:
        "Enter a full Base Mainnet wallet address (0x…40 hex chars), investigation UUID, transaction hash, or block number.",
    };
  }
  if (EVM_ADDRESS_RE.test(value)) {
    return { kind: "wallet", value };
  }
  const shortened = SHORTENED_ADDRESS_RE.exec(value);
  if (shortened && shortened[1] && shortened[2]) {
    return {
      kind: "shortened_address",
      value,
      prefix: shortened[1],
      suffix: shortened[2],
    };
  }
  if (TX_HASH_RE.test(value)) {
    return { kind: "transaction", value };
  }
  if (BLOCK_NUMBER_RE.test(value)) {
    return { kind: "block", value };
  }
  if (UUID_RE.test(value)) {
    return { kind: "investigation", value };
  }
  if (HEX_ONLY_RE.test(value)) {
    return {
      kind: "incomplete_hex",
      value,
      reason:
        value.length < 42
          ? `Incomplete address (${value.length - 2} of 40 hex characters). Enter the full 42-character 0x address to query on-chain data.`
          : `Unrecognized hex length (${value.length - 2} hex characters). Enter a 42-character wallet address or 66-character transaction hash.`,
    };
  }
  return {
    kind: "invalid",
    value,
    reason:
      "Input must be a valid 42-character EVM address (0x…), 66-character transaction hash, block number, or investigation UUID.",
  };
}
