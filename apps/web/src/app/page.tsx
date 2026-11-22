import Link from "next/link";
import { ArrowRight, Cctv, Droplets, Sun } from "lucide-react";

import { BrandLink } from "@/components/app/brand";
import { Button } from "@/components/ui/button";
import { SystemStatusCard } from "@/features/system-status/system-status-card";

// Rendered per request so the status card reflects the live backend.
export const dynamic = "force-dynamic";

const categories = [
  {
    name: "Solar systems",
    description: "On-grid, off-grid and hybrid, sized to your usage.",
    Icon: Sun,
  },
  { name: "CCTV", description: "Coverage planned for homes, shops and offices.", Icon: Cctv },
  {
    name: "Water purifiers",
    description: "RO, UV and UF matched to your water quality.",
    Icon: Droplets,
  },
];

export default function HomePage() {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b bg-card">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
          <BrandLink />
          <Button asChild size="sm" variant="outline">
            <Link href="/app">Open the app</Link>
          </Button>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-12 sm:px-6">
        <section className="max-w-2xl space-y-4">
          <p className="text-sm font-medium text-primary">Sales · Recommendations · Service</p>
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
            The right system for every customer, and service that follows through.
          </h1>
          <p className="text-muted-foreground">
            Explainable product recommendations, quotations, installations and after-sales service
            in one place. Answer a few questions and see which products fit, and why.
          </p>
          <div className="flex flex-wrap gap-3 pt-2">
            <Button asChild>
              <Link href="/app/recommend">
                Find the right system
                <ArrowRight aria-hidden />
              </Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/app">Open the app</Link>
            </Button>
          </div>
        </section>

        <section aria-labelledby="categories-heading" className="mt-10">
          <h2 id="categories-heading" className="sr-only">
            Product categories
          </h2>
          <ul className="grid gap-4 sm:grid-cols-3">
            {categories.map(({ name, description, Icon }) => (
              <li key={name} className="rounded-lg border bg-card p-5">
                <Icon aria-hidden className="size-5 text-primary" />
                <p className="mt-3 font-medium">{name}</p>
                <p className="mt-1 text-sm text-muted-foreground">{description}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="mt-10 max-w-md">
          <SystemStatusCard />
        </section>
      </main>
    </div>
  );
}
