import Link from "next/link";

/** Voltline mark: a bolt cut from a rounded square — energy, security, flow. */
export function BrandMark({ className = "size-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <rect width="32" height="32" rx="8" className="fill-primary" />
      <path d="M18.5 5 9 18h6l-1.5 9L23 14h-6l1.5-9Z" className="fill-primary-foreground" />
    </svg>
  );
}

export function BrandLink({ href = "/" }: { href?: string }) {
  return (
    <Link
      href={href}
      className="flex items-center gap-2 rounded-md text-base font-semibold tracking-tight focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
    >
      <BrandMark />
      <span>
        Volt<span className="text-primary">line</span>
      </span>
    </Link>
  );
}
