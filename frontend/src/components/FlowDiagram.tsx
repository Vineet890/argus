/**
 * Abstract, continuously animated workflow diagram for the Veridict hero.
 * Open, box-free SVG choreography sitting directly on the canvas:
 *   Signals (Filings / Market / News) → Evidence → Policy Gate → Decision
 * Zero blue/cyan/purple, zero gradients, pure Obsidian/Alabaster + Burnished Gold + Sage.
 */
export function FlowDiagram() {
  return (
    <div
      className="relative w-full select-none py-4"
      aria-label="Continuous workflow diagram showing signals flowing through evidence synthesis, policy evaluation, and human decision."
    >
      <svg
        viewBox="0 0 460 360"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="flow-diagram h-auto w-full overflow-visible"
      >
        {/* Subtle horizontal datum guides (architectural alignment, zero boxes) */}
        <line x1="0" y1="88" x2="460" y2="88" stroke="var(--border)" strokeWidth="1" strokeDasharray="2 6" />
        <line x1="0" y1="180" x2="460" y2="180" stroke="var(--border)" strokeWidth="1" strokeDasharray="2 6" />
        <line x1="0" y1="272" x2="460" y2="272" stroke="var(--border)" strokeWidth="1" strokeDasharray="2 6" />

        {/* === STATIC BASE PATHS (whisper-thin architectural tracks) === */}
        {/* Incoming 3 signal curves → Evidence node (196, 180) */}
        <path
          d="M58 88 C126 88, 128 164, 196 180"
          stroke="var(--border-strong)"
          strokeWidth="1.25"
        />
        <path
          d="M58 180 L196 180"
          stroke="var(--border-strong)"
          strokeWidth="1.25"
        />
        <path
          d="M58 272 C126 272, 128 196, 196 180"
          stroke="var(--border-strong)"
          strokeWidth="1.25"
        />

        {/* Evidence (196, 180) → Policy Gate (298, 180) */}
        <path
          d="M196 180 L298 180"
          stroke="var(--border-strong)"
          strokeWidth="1.25"
        />

        {/* Policy Gate (298, 180) → 3 outcomes */}
        {/* Cleared (top) */}
        <path
          d="M298 180 C346 180, 348 106, 404 106"
          stroke="var(--border-strong)"
          strokeWidth="1.25"
        />
        {/* Human Decision (center, primary) */}
        <path
          d="M298 180 L404 180"
          stroke="var(--border-strong)"
          strokeWidth="1.25"
        />
        {/* Held / Abstain (bottom) */}
        <path
          d="M298 180 C346 180, 348 254, 404 254"
          stroke="var(--border-strong)"
          strokeWidth="1.25"
        />

        {/* === CONTINUOUS ANIMATED SIGNAL PULSES === */}
        <path
          d="M58 88 C126 88, 128 164, 196 180"
          stroke="var(--foreground)"
          strokeWidth="1.5"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-1"
        />
        <path
          d="M58 180 L196 180"
          stroke="var(--signal)"
          strokeWidth="1.6"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-2"
        />
        <path
          d="M58 272 C126 272, 128 196, 196 180"
          stroke="var(--foreground)"
          strokeWidth="1.5"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-3"
        />

        {/* Synthesis → Policy */}
        <path
          d="M196 180 L298 180"
          stroke="var(--signal)"
          strokeWidth="1.75"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-4"
        />

        {/* Policy → Outcomes */}
        <path
          d="M298 180 C346 180, 348 106, 404 106"
          stroke="var(--success)"
          strokeWidth="1.5"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-5"
        />
        <path
          d="M298 180 L404 180"
          stroke="var(--signal)"
          strokeWidth="1.75"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-6"
        />
        <path
          d="M298 180 C346 180, 348 254, 404 254"
          stroke="var(--muted-foreground)"
          strokeWidth="1.4"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-7"
        />

        {/* === SOURCE NODES (left) === */}
        <g>
          <circle cx="58" cy="88" r="10" stroke="var(--border-strong)" strokeWidth="1" fill="var(--background)" />
          <circle cx="58" cy="88" r="3" fill="var(--foreground)" className="node-breathe node-breathe-1" />
          <text x="58" y="64" textAnchor="middle" className="flow-label">
            FILINGS
          </text>
        </g>

        <g>
          <circle cx="58" cy="180" r="10" stroke="var(--border-strong)" strokeWidth="1" fill="var(--background)" />
          <circle cx="58" cy="180" r="3" fill="var(--signal)" className="node-breathe node-breathe-2" />
          <text x="58" y="156" textAnchor="middle" className="flow-label">
            MARKET
          </text>
        </g>

        <g>
          <circle cx="58" cy="272" r="10" stroke="var(--border-strong)" strokeWidth="1" fill="var(--background)" />
          <circle cx="58" cy="272" r="3" fill="var(--foreground)" className="node-breathe node-breathe-3" />
          <text x="58" y="302" textAnchor="middle" className="flow-label">
            EVENTS
          </text>
        </g>

        {/* === EVIDENCE SYNTHESIS NODE === */}
        <g>
          <circle cx="196" cy="180" r="24" stroke="var(--border)" strokeWidth="1" className="ring-expand ring-expand-1" />
          <circle cx="196" cy="180" r="16" fill="var(--card)" stroke="var(--border-strong)" strokeWidth="1.25" />
          <circle cx="196" cy="180" r="4.5" fill="var(--foreground)" />
          <text x="196" y="140" textAnchor="middle" className="flow-label-strong">
            EVIDENCE
          </text>
          <text x="196" y="216" textAnchor="middle" className="flow-sub">
            Indexed &amp; cited
          </text>
        </g>

        {/* === POLICY GATE NODE (rotated diamond — institutional authority) === */}
        <g>
          <rect
            x="284"
            y="166"
            width="28"
            height="28"
            transform="rotate(45 298 180)"
            fill="var(--card)"
            stroke="var(--border-strong)"
            strokeWidth="1.25"
          />
          <rect
            x="293.5"
            y="175.5"
            width="9"
            height="9"
            transform="rotate(45 298 180)"
            fill="var(--signal)"
            className="node-breathe node-breathe-2"
          />
          <text x="298" y="138" textAnchor="middle" className="flow-label-strong">
            POLICY
          </text>
          <text x="298" y="220" textAnchor="middle" className="flow-sub">
            Deterministic
          </text>
        </g>

        {/* === OUTCOME NODES (right) === */}
        <g>
          <circle cx="404" cy="106" r="11" fill="var(--background)" stroke="var(--success)" strokeOpacity="0.45" strokeWidth="1.2" />
          <circle cx="404" cy="106" r="3.5" fill="var(--success)" className="node-breathe node-breathe-3" />
          <text x="404" y="82" textAnchor="middle" className="flow-label">
            CLEARED
          </text>
        </g>

        <g>
          <circle cx="404" cy="180" r="21" stroke="var(--signal)" strokeOpacity="0.35" strokeWidth="1" className="ring-expand ring-expand-2" />
          <circle cx="404" cy="180" r="13.5" fill="var(--card)" stroke="var(--signal)" strokeWidth="1.4" />
          {/* Tiny Veridict twin-blade apex inside final decision node */}
          <path d="M398.5 176H401.2L404 183.4L402.7 185.6L398.5 176Z" fill="var(--foreground)" />
          <path d="M409.5 176H406.8L404 183.4L405.3 185.6L409.5 176Z" fill="var(--foreground)" fillOpacity="0.38" />
          <text x="404" y="150" textAnchor="middle" className="flow-label-strong">
            REVIEW
          </text>
        </g>

        <g>
          <circle cx="404" cy="254" r="11" fill="var(--background)" stroke="var(--border-strong)" strokeWidth="1.2" />
          <circle cx="404" cy="254" r="3.5" fill="var(--muted-foreground)" className="node-breathe node-breathe-1" />
          <text x="404" y="284" textAnchor="middle" className="flow-label">
            HELD
          </text>
        </g>

        {/* Quiet bottom audit baseline */}
        <line x1="58" y1="328" x2="404" y2="328" stroke="var(--border)" strokeWidth="1" />
        <line x1="196" y1="226" x2="196" y2="328" stroke="var(--border)" strokeWidth="1" strokeDasharray="2 4" />
        <line x1="298" y1="230" x2="298" y2="328" stroke="var(--border)" strokeWidth="1" strokeDasharray="2 4" />
        <line x1="404" y1="292" x2="404" y2="328" stroke="var(--border)" strokeWidth="1" strokeDasharray="2 4" />
        <circle cx="196" cy="328" r="2.5" fill="var(--muted-foreground)" />
        <circle cx="298" cy="328" r="2.5" fill="var(--muted-foreground)" />
        <circle cx="404" cy="328" r="2.5" fill="var(--signal)" className="node-breathe node-breathe-2" />
        <path
          d="M58 328 L404 328"
          stroke="var(--foreground)"
          strokeOpacity="0.45"
          strokeWidth="1.2"
          strokeLinecap="round"
          className="flow-pulse flow-pulse-audit"
        />
        <text x="231" y="348" textAnchor="middle" className="flow-sub-caps">
          APPEND-ONLY AUDIT LEDGER
        </text>
      </svg>
    </div>
  );
}
