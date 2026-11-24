import type { SVGProps } from 'react'

type MarkProps = SVGProps<SVGSVGElement> & { title?: string }

export function RavenMark({ title = 'RAVEN', ...props }: MarkProps) {
  return <svg viewBox="0 0 64 64" role="img" aria-label={title} {...props}>
    <defs>
      <linearGradient id="raven-mark-gradient" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor="#7668dc" />
        <stop offset="1" stopColor="#5142b9" />
      </linearGradient>
    </defs>
    <rect x="1" y="1" width="62" height="62" rx="18" fill="url(#raven-mark-gradient)" />
    <path d="M20 14h17c11 0 18 6 18 16 0 7-4 12-10 14l11 16H43L32 46h-3v14h-9V14Zm9 9v15h7c6 0 9-2 9-7s-3-8-9-8h-7Z" fill="#fff" fillRule="evenodd" />
    <path d="M14 39c2 8 6 13 12 16" fill="none" stroke="#dcd7ff" strokeLinecap="round" strokeWidth="2" opacity=".9" />
  </svg>
}

export function RavenLogo({ className = '', symbolOnly = false, title = 'RAVEN' }: { className?: string; symbolOnly?: boolean; title?: string }) {
  return <span className={`raven-logo ${symbolOnly ? 'raven-logo-symbol-only' : ''} ${className}`.trim()} aria-label={title}>
    <RavenMark aria-hidden="true" title="" />
    {!symbolOnly && <span className="raven-wordmark">RAVEN</span>}
  </span>
}
