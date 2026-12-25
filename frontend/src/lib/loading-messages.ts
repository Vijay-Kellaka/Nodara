export const LOADING_MESSAGES = {
  network: ["Checking Base Mainnet RPC...", "Verifying chain ID 8453...", "Reading latest block..."],
  walletOverview: ["Resolving wallet address...", "Fetching on-chain data...", "Reading ETH balance..."],
  transfers: ["Fetching on-chain data...", "Reading transfer history...", "Normalizing records..."],
  activity: [
    "Tracing wallet activity...",
    "Gathering evidence...",
    "Aggregating asset flows...",
    "Correlating activity...",
  ],
  risk: [
    "Analyzing risk indicators...",
    "Gathering evidence...",
    "Evaluating deterministic rules...",
    "Reviewing evidence...",
  ],
  investigationCreate: [
    "Preparing investigation...",
    "Fetching on-chain data...",
    "Tracing wallet activity...",
    "Analyzing risk indicators...",
    "Persisting findings...",
  ],
  aiSummary: [
    "Reviewing evidence...",
    "Correlating activity...",
    "Synthesizing grounded summary...",
  ],
  aiAsk: [
    "Reviewing evidence...",
    "Querying investigation tools...",
    "Verifying citations...",
  ],
} as const;
