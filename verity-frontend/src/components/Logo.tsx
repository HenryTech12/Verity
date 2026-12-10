export function Logo({ className = 'size-10' }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden="true" focusable="false">
      <rect width="64" height="64" rx="16" fill="#183b2c" />
      <path d="M32 11 14 18v13c0 11 8 19 18 23 10-4 18-12 18-23V18z" fill="#c8f169" />
      <path d="m23 32 6.5 6.5L42 26" fill="none" stroke="#183b2c" strokeWidth="5.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
