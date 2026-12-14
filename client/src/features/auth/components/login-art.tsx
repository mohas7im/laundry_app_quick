/** The animated washing-machine illustration (CSS-only motion, styled in ../login.css). */
export function LoginArt() {
  return (
    <svg
      className="lg-art"
      viewBox="0 0 400 315"
      role="img"
      aria-label="Animated washing machine with rotating laundry and floating bubbles"
    >
      <defs>
        <linearGradient id="lg-case" x2="1" y2="1">
          <stop stopColor="#fff" />
          <stop offset="1" stopColor="#b9d9f1" />
        </linearGradient>
        <radialGradient id="lg-glass">
          <stop stopColor="#339fd0" />
          <stop offset="1" stopColor="#102c66" />
        </radialGradient>
        <clipPath id="lg-clip">
          <circle cx="200" cy="165" r="61" />
        </clipPath>
      </defs>
      <ellipse cx="200" cy="280" rx="116" ry="15" fill="#09265c" opacity=".35" />
      <g className="lg-machine">
        <rect x="112" y="40" width="176" height="232" rx="24" fill="#09265c" opacity=".35" transform="translate(8 7)" />
        <rect x="112" y="40" width="176" height="232" rx="24" fill="url(#lg-case)" />
        <path d="M112 91h176" stroke="#9ebbd4" />
        <rect x="128" y="56" width="72" height="20" rx="6" fill="#dbe9f4" />
        <rect x="137" y="62" width="38" height="7" rx="3" fill="#81a5c3" />
        <circle cx="259" cy="66" r="12" fill="#204a87" />
        <circle cx="259" cy="66" r="7" fill="#88e3ed" />
        <circle cx="200" cy="165" r="78" fill="#86a6c9" />
        <circle cx="200" cy="165" r="70" fill="#e9f4fc" />
        <circle cx="200" cy="165" r="61" fill="url(#lg-glass)" />
        <g clipPath="url(#lg-clip)">
          <g className="lg-drum">
            <path d="M140 175 Q160 120 195 155 T259 152 L260 230H135Z" fill="#4fcfe3" />
            <path d="M140 190 Q175 155 204 190 T260 173 L260 230H135Z" fill="#b4edf5" />
            <path d="M153 145l18-17 18 5 10 22-12 8-7-9-14 18-16-13z" fill="#fff" opacity=".9" />
            <circle cx="224" cy="143" r="7" fill="#fff" opacity=".6" />
          </g>
        </g>
        <path d="M151 147Q166 116 200 115" stroke="white" strokeWidth="5" strokeLinecap="round" opacity=".55" />
        <rect x="232" y="242" width="37" height="12" rx="4" fill="#9cb7d1" />
      </g>
      <g className="lg-bubble">
        <circle cx="72" cy="94" r="20" fill="#b6f4ff" fillOpacity=".13" stroke="#b6f4ff" strokeOpacity=".7" />
        <path d="M61 91q2-8 9-9" stroke="white" strokeWidth="2" fill="none" strokeLinecap="round" />
      </g>
      <g className="lg-bubble lg-b2">
        <circle cx="324" cy="120" r="13" fill="#b6f4ff" fillOpacity=".2" stroke="#b6f4ff" />
      </g>
      <g className="lg-bubble lg-b3">
        <circle cx="310" cy="52" r="7" fill="#b6f4ff" opacity=".65" />
        <path d="M75 205h20m-10-10v20" stroke="#a6f3f9" strokeWidth="3" strokeLinecap="round" />
      </g>
      <g className="lg-orbit" fill="none" stroke="#77faff" strokeWidth="2.5" strokeLinecap="round">
        <ellipse cx="200" cy="165" rx="160" ry="90" transform="rotate(-24 200 165)" strokeDasharray="80 700" />
        <ellipse cx="200" cy="165" rx="160" ry="90" transform="rotate(-24 200 165)" opacity=".15" />
      </g>
      <g transform="translate(298 12)">
        <g className="lg-shirt">
          <path
            d="M15 8 28 2Q38 16 48 2L61 8 76 24 63 38 55 30 55 68 21 68 21 30 13 38 0 24Z"
            fill="#e7faff"
            stroke="#8dd9f5"
            strokeWidth="2"
          />
        </g>
      </g>
      <g className="lg-extra-bubbles" fill="#b6f4ff" fillOpacity=".12" stroke="#b6f4ff">
        <circle cx="45" cy="245" r="11" />
        <circle cx="345" cy="220" r="19" />
        <circle cx="100" cy="40" r="8" />
      </g>
    </svg>
  )
}
