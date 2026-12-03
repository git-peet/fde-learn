import { useState } from "react"

import type { AuditLogPublic, OutboxEventPublic } from "@/client"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

interface EventFeedProps {
  audit: AuditLogPublic[]
  events: OutboxEventPublic[]
}

function payloadPreview(value: unknown): string {
  if (value === null || value === undefined) return "—"
  const text = JSON.stringify(value)
  return text.length > 160 ? `${text.slice(0, 157)}…` : text
}

export default function EventFeed({ audit, events }: EventFeedProps) {
  const [auditFilter, setAuditFilter] = useState("")
  const [eventFilter, setEventFilter] = useState("")

  const visibleAudit = audit.filter((row) =>
    auditFilter
      ? row.action.toLowerCase().includes(auditFilter.toLowerCase()) ||
        row.entity.toLowerCase().includes(auditFilter.toLowerCase())
      : true,
  )
  const visibleEvents = events.filter((row) =>
    eventFilter
      ? row.event_type.toLowerCase().includes(eventFilter.toLowerCase())
      : true,
  )

  return (
    <Tabs defaultValue="audit">
      <TabsList>
        <TabsTrigger value="audit">Audit log</TabsTrigger>
        <TabsTrigger value="events">Outbox events</TabsTrigger>
      </TabsList>

      <TabsContent value="audit" className="flex flex-col gap-3">
        <div className="flex flex-col gap-1 sm:max-w-xs">
          <Label htmlFor="audit-filter">Filter by action or entity</Label>
          <Input
            id="audit-filter"
            value={auditFilter}
            placeholder="order_created, order, payment…"
            onChange={(event) => setAuditFilter(event.target.value)}
          />
        </div>
        {visibleAudit.length === 0 ? (
          <p className="text-muted-foreground">No audit rows match.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Action</TableHead>
                <TableHead>Entity</TableHead>
                <TableHead>Data</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visibleAudit.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="whitespace-nowrap">
                    {new Date(row.created_at).toLocaleString()}
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline">{row.action}</Badge>
                  </TableCell>
                  <TableCell>{row.entity}</TableCell>
                  <TableCell
                    className="max-w-[22rem] truncate font-mono text-xs"
                    aria-label={`Audit data for ${row.action}`}
                  >
                    {payloadPreview(row.data)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </TabsContent>

      <TabsContent value="events" className="flex flex-col gap-3">
        <div className="flex flex-col gap-1 sm:max-w-xs">
          <Label htmlFor="event-filter">Filter by event type</Label>
          <Input
            id="event-filter"
            value={eventFilter}
            placeholder="order_paid, refund_approved…"
            onChange={(event) => setEventFilter(event.target.value)}
          />
        </div>
        {visibleEvents.length === 0 ? (
          <p className="text-muted-foreground">No events match.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Sequence</TableHead>
                <TableHead>Payload</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visibleEvents.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="whitespace-nowrap">
                    {new Date(row.created_at).toLocaleString()}
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline">{row.event_type}</Badge>
                  </TableCell>
                  <TableCell className="tabular-nums">
                    {row.sequence ?? "—"}
                  </TableCell>
                  <TableCell
                    className="max-w-[22rem] truncate font-mono text-xs"
                    aria-label={`Event payload for ${row.event_type}`}
                  >
                    {payloadPreview(row.payload)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </TabsContent>
    </Tabs>
  )
}
