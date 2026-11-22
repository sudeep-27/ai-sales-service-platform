import { Package } from "lucide-react";

import { cn } from "@/lib/utils";

interface ProductImageProps {
  url: string | null | undefined;
  alt: string;
  className?: string;
}

/**
 * Product photo from an external https URL. A plain <img> is used on purpose: images are
 * hosted wherever the catalogue manager put them, and next/image would need every host
 * allow-listed in advance. No referrer is sent to the image host.
 */
export function ProductImage({ url, alt, className }: ProductImageProps) {
  if (!url) {
    return (
      <span
        role="img"
        aria-label={alt ? `${alt} (no photo)` : "No photo"}
        className={cn(
          "flex items-center justify-center rounded-md bg-secondary text-muted-foreground",
          className,
        )}
      >
        <Package aria-hidden className="size-1/3 min-h-4 min-w-4" />
      </span>
    );
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element -- external, admin-supplied hosts (see above)
    <img
      src={url}
      alt={alt}
      loading="lazy"
      referrerPolicy="no-referrer"
      className={cn("rounded-md bg-secondary object-cover", className)}
      onError={(event) => {
        event.currentTarget.style.visibility = "hidden";
      }}
    />
  );
}
