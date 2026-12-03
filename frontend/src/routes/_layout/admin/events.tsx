import { useQuery } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"

import { AdminEventsService, UsersService } from "@/client"
import EventFeed from "@/components/Admin/EventFeed"
import { QueryState } from "@/components/Common/QueryState"
import { Skeleton } from "@/components/ui/skeleton"

const PAGE_SIZE = 50

export const Route = createFileRoute("/_layout/admin/events")({
  component: AdminEvents,
  beforeLoad: async () => {
    const { data: user } = await UsersService.readUserMe()
    if (!user.is_superuser) {
      throw redirect({ to: "/" })
    }
  },
  head: () => ({
    meta: [{ title: "Events - Kade Koffie" }],
  }),
})

function AdminEvents() {
  const auditQuery = useQuery({
    queryKey: ["admin-audit"],
    queryFn: async () =>
      (
        await AdminEventsService.eventsListAudit({
          query: { skip: 0, limit: PAGE_SIZE },
        })
      ).data,
  })

  const eventsQuery = useQuery({
    queryKey: ["admin-events"],
    queryFn: async () =>
      (
        await AdminEventsService.eventsListEvents({
          query: { skip: 0, limit: PAGE_SIZE },
        })
      ).data,
  })

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Events</h1>
        <p className="text-muted-foreground">
          Every recorded action and every published outbox event, newest first.
          The outbox has no consumer yet; the sequence is an ordering aid only.
        </p>
      </div>

      <QueryState
        isPending={auditQuery.isPending || eventsQuery.isPending}
        isError={auditQuery.isError || eventsQuery.isError}
        error={auditQuery.error ?? eventsQuery.error}
        isEmpty={
          (auditQuery.data?.length ?? 0) + (eventsQuery.data?.length ?? 0) === 0
        }
        emptyTitle="Nothing recorded yet"
        emptyHint="Events appear as orders move through their lifecycle."
        onRetry={() => {
          void auditQuery.refetch()
          void eventsQuery.refetch()
        }}
        skeleton={<Skeleton className="h-64 w-full" />}
      >
        <EventFeed
          audit={auditQuery.data ?? []}
          events={eventsQuery.data ?? []}
        />
      </QueryState>
    </div>
  )
}
