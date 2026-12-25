"use client";

import { formatBlockNumber } from "@/lib/format";

interface ChainFlowVisualProps {
  latestBlock: number | null;
  connected: boolean;
}

/**
 * Lightweight, monochrome connected-block visualization communicating live chain state.
 * Uses pure SVG + CSS keyframes and disables movement under prefers-reduced-motion.
 */
export function ChainFlowVisual({ latestBlock, connected }: ChainFlowVisualProps) {
  const blocks =
    latestBlock !== null
      ? [latestBlock - 3, latestBlock - 2, latestBlock - 1, latestBlock]
      : [null, null, null, null];

  return (
    <div
      className="flex flex-col gap-2 rounded-lg border border-border bg-surface px-4 py-3.5 shadow-[var(--shadow-xs)]"
      aria-label={
        connected && latestBlock !== null
          ? `Connected to Base Mainnet at block ${formatBlockNumber(latestBlock)}`
          : "Base Mainnet chain status visualization"
      }
    >
      <div className="flex items-center justify-between text-[11px]">
        <span className="font-medium uppercase tracking-wider text-text-muted">
          Base Mainnet Chain
        </span>
        <span className="inline-flex items-center gap-1.5 font-mono text-[10px] text-text-secondary">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              connected ? "bg-ok-fg nodara-pulse" : "bg-text-muted"
            }`}
            aria-hidden="true"
          />
          {connected ? "Live" : "Idle"}
        </span>
      </div>

      <svg
        viewBox="0 0 360 44"
        className="h-11 w-full overflow-visible"
        role="img"
        aria-hidden="true"
      >
        {/* Connecting edges */}
        {[0, 1, 2].map((i) => {
          const x1 = 68 + i * 94;
          const x2 = x1 + 26;
          return (
            <g key={`edge-${i}`}>
              <line
                x1={x1}
                y1={22}
                x2={x2}
                y2={22}
                stroke="var(--border-strong)"
                strokeWidth="1.25"
              />
              {connected && (
                <line
                  x1={x1}
                  y1={22}
                  x2={x2}
                  y2={22}
                  stroke="var(--text-secondary)"
                  strokeWidth="1.5"
                  strokeDasharray="6 20"
                  className="nodara-flow-line"
                  style={{ animationDelay: `${i * 0.4}s` }}
                />
              )}
              <circle cx={x1} cy={22} r="2" fill="var(--border-strong)" />
              <circle cx={x2} cy={22} r="2" fill="var(--border-strong)" />
            </g>
          );
        })}

        {/* Connected block nodes */}
        {blocks.map((blockNum, idx) => {
          const x = idx * 94;
          const isHead = idx === 3;
          return (
            <g
              key={`block-${idx}`}
              className={isHead && connected ? "nodara-block-head" : undefined}
            >
              <rect
                x={x}
                y={6}
                width={68}
                height={32}
                rx={5}
                fill={isHead && connected ? "var(--surface-subtle)" : "var(--surface)"}
                stroke={isHead && connected ? "var(--text)" : "var(--border-strong)"}
                strokeWidth={isHead && connected ? "1.25" : "1"}
              />
              <text
                x={x + 34}
                y={19}
                textAnchor="middle"
                fill="var(--text-muted)"
                fontSize="7.5"
                fontFamily="var(--font-mono)"
                letterSpacing="0.06em"
              >
                {isHead ? "HEAD" : `HEAD-${3 - idx}`}
              </text>
              <text
                x={x + 34}
                y={30.5}
                textAnchor="middle"
                fill={isHead ? "var(--text)" : "var(--text-secondary)"}
                fontSize="8.5"
                fontWeight={isHead ? "600" : "500"}
                fontFamily="var(--font-mono)"
              >
                {blockNum !== null ? `#${String(blockNum).slice(-6)}` : "—"}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
