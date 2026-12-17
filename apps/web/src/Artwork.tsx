// A procedural sleeve for the original demo, drawn with SVG paths.
export default function Artwork() {
  return (
    <svg viewBox="0 0 360 186" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id="sky" x2="0.2" y2="1">
          <stop stopColor="#1c1649" />
          <stop offset=".42" stopColor="#785acb" />
          <stop offset=".72" stopColor="#ffa789" />
          <stop offset="1" stopColor="#5b4288" />
        </linearGradient>
        <linearGradient id="sun" x2="0" y2="1">
          <stop stopColor="#fff6c4" />
          <stop offset="1" stopColor="#ffb477" />
        </linearGradient>
        <filter id="grain">
          <feTurbulence
            type="fractalNoise"
            baseFrequency=".72"
            numOctaves="3"
            stitchTiles="stitch"
          />
        </filter>
      </defs>
      <path fill="url(#sky)" d="M0 0H360V186H0Z" />
      <circle cx="244" cy="78" r="40" fill="url(#sun)" />
      <path d="M0 79L70 59L122 93L169 78L211 100L265 84L291 96L360 59V186H0Z" fill="#73519e" />
      <path
        d="M0 49L49 72L84 75L152 111L188 105L222 120L260 108L317 72L360 60V186H0Z"
        fill="#3b286a"
      />
      <path d="M0 61L60 98L86 101L128 125L213 129L293 116L360 84V186H0Z" fill="#171238" />
      <path d="M89 186L202 126H216L350 186Z" fill="#2e2449" />
      <path d="M109 186L204 126L162 157L123 186M324 186L214 126L316 186" fill="#ad8cb4" />
      <path d="M196 186L207 152L205 186M207 148L209 132V148" fill="#ffce9f" />
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <g
          key={i}
          transform={`translate(${197 - 178 * 0.59 ** i} ${129 + 26 * 0.63 ** i}) scale(${0.59 ** i})`}
        >
          <path stroke="#171431" strokeWidth="4" d="M0 0V-155M-29-124H42M-16-141H22" />
          <path
            d="M-22-124 Q35-66 87-95 M20-124 Q61-74 126-99"
            stroke="#171431"
            fill="none"
            strokeWidth="1.5"
          />
        </g>
      ))}
      <path d="M0 0H360V186H0Z" opacity=".2" filter="url(#grain)" />
    </svg>
  )
}
