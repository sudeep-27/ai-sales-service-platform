"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { DataTable, EmptyState, Pagination, type Column } from "@/components/data/data-table";
import { SearchInput } from "@/components/data/search-input";
import { StatusBadge } from "@/components/domain/status-badge";
import { AccessDenied } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { ticketsApi, type TicketListItem, type TicketPriority } from "../api";
import {
  DEFAULT_TICKET_QUERY,
  PRIORITIES,
  PRIORITY_LABELS,
  TICKET_VIEW_LABELS,
  hasActiveTicketFilters,
  parseTicketQuery,
  serializeTicketQuery,
  slaBadge,
  slaText,
  viewsFor,
  type TicketQuery,
} from "../query";

const DEBOUNCE_MS = 350;

export function TicketsList() {
  const { user } = useSession();
  if (!can(user, "ticket:read")) {
    return (
      <>
        <PageHeader
          title="Service tickets"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Service tickets" }]}
        />
        <AccessDenied description="Service tickets are not available for your role." />
      </>
    );
  }
  return <TicketsListContent />;
}

function TicketsListContent() {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const isTechnician = user.role === "technician";
  const now = useNow();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const query = useMemo(
    () => parseTicketQuery(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );
  const tickets = useAsync(() => ticketsApi.list(query), [query]);

  const go = (next: TicketQuery) => {
    const qs = serializeTicketQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const update = (patch: Partial<TicketQuery>) => go({ ...query, page: 1, ...patch });

  const [search, setSearch] = useState<string | null>(null);
  useEffect(() => {
    if (search === null) return;
    const timer = window.setTimeout(() => {
      go({ ...query, page: 1, q: search });
      setSearch(null);
    }, DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- go() is recreated each render
  }, [search, query]);

  const columns: Column<TicketListItem>[] = [
    {
      id: "ticket",
      header: "Ticket",
      cell: (t) => (
        <div className="min-w-0">
          <Link
            href={`/app/tickets/${t.id}`}
            className="font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {t.subject}
          </Link>
          <p className="font-mono text-xs text-muted-foreground">
            {t.ticket_number}
            {t.product_name ? ` · ${t.product_name}` : ""}
          </p>
        </div>
      ),
    },
    {
      id: "customer",
      header: "Customer",
      className: isCustomer ? "hidden" : "hidden md:table-cell",
      cell: (t) => t.customer_name,
    },
    {
      id: "priority",
      header: "Priority",
      className: "hidden sm:table-cell",
      cell: (t) => <StatusBadge status={t.priority} />,
    },
    {
      id: "sla",
      header: "Service level",
      className: isCustomer ? "hidden" : undefined,
      cell: (t) => (
        <div className="space-y-1">
          <StatusBadge status={slaBadge(t.sla_state)} />
          <p className="text-xs text-muted-foreground">{slaText(t.sla_due_at, t.sla_state, now)}</p>
        </div>
      ),
    },
    { id: "status", header: "Status", cell: (t) => <StatusBadge status={t.status} /> },
    {
      id: "assignee",
      header: isCustomer ? "Technician" : "Assigned to",
      className: "hidden lg:table-cell",
      cell: (t) => t.assignee_name ?? <span className="text-muted-foreground">Not yet</span>,
    },
  ];

  return (
    <>
      <PageHeader
        title={isCustomer ? "My service requests" : isTechnician ? "My tickets" : "Service tickets"}
        description={
          isCustomer
            ? "Problems you reported, and what we are doing about them."
            : isTechnician
              ? "Tickets assigned to you or with a visit you are on. Most urgent first."
              : "Every complaint has an owner and a deadline. Most urgent first."
        }
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Service tickets" }]}
        actions={
          can(user, "ticket:create") ? (
            <Button asChild>
              <Link href="/app/tickets/new">
                <Plus aria-hidden />
                {isCustomer ? "Report a problem" : "New ticket"}
              </Link>
            </Button>
          ) : null
        }
      />

      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Show">
        {viewsFor(user.role).map((view) => (
          <Button
            key={view}
            size="sm"
            variant={query.view === view ? "default" : "outline"}
            aria-pressed={query.view === view}
            onClick={() => update({ view })}
          >
            {TICKET_VIEW_LABELS[view]}
          </Button>
        ))}
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SearchInput
          className="sm:col-span-2"
          label="Search tickets"
          placeholder={
            isCustomer ? "Ticket number or title…" : "Ticket number, title, customer or product…"
          }
          value={search ?? query.q}
          onChange={setSearch}
        />
        {!isCustomer ? (
          <div>
            <Label htmlFor="ticket-priority" className="sr-only">
              Priority
            </Label>
            <Select
              id="ticket-priority"
              value={query.priority}
              onChange={(e) => update({ priority: e.target.value as TicketPriority | "" })}
            >
              <option value="">Any priority</option>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {PRIORITY_LABELS[p]}
                </option>
              ))}
            </Select>
          </div>
        ) : null}
      </div>
      {hasActiveTicketFilters(query) ? (
        <div className="mb-4">
          <Button variant="ghost" size="sm" onClick={() => go(DEFAULT_TICKET_QUERY)}>
            Clear filters
          </Button>
        </div>
      ) : null}

      <DataTable
        caption="Service tickets"
        columns={columns}
        rows={tickets.data?.items}
        getRowId={(t) => t.id}
        status={tickets.status}
        error={tickets.error}
        onRetry={tickets.reload}
        empty={
          <EmptyState
            title={query.view === "breaching" ? "Nothing past its deadline" : "No tickets here"}
            description={
              isCustomer
                ? "If something is not working, use “Report a problem”."
                : "New complaints appear here as soon as they are raised."
            }
          />
        }
        footer={
          tickets.data && tickets.data.total > 0 ? (
            <Pagination
              page={tickets.data.page}
              pageSize={tickets.data.page_size}
              total={tickets.data.total}
              onPageChange={(page) => go({ ...query, page })}
              noun="tickets"
            />
          ) : null
        }
      />
    </>
  );
}
