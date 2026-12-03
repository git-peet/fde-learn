import type { OrderTimelineEntryPublic } from "@/client"

const LABELS: Record<string, string> = {
  order_created: "Order placed",
  order_paid: "Payment received",
  order_cancelled: "Order cancelled",
  order_shipped: "Shipped",
  order_delivered: "Delivered",
  refund_requested: "Refund requested",
  refund_approved: "Refund approved",
  refund_rejected: "Refund rejected",
}

interface OrderTimelineProps {
  entries?: OrderTimelineEntryPublic[]
}

export default function OrderTimeline({ entries }: OrderTimelineProps) {
  if (!entries || entries.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No history is recorded for this order yet.
      </p>
    )
  }

  return (
    <ol aria-label="Order timeline" className="flex flex-col gap-3">
      {entries.map((entry) => (
        <li
          key={`${entry.event_type}-${entry.created_at}`}
          className="flex flex-col gap-1 border-l-2 border-border pl-3"
        >
          <span className="text-sm font-medium">
            {LABELS[entry.event_type] ?? entry.event_type}
          </span>
          <span className="text-xs text-muted-foreground">
            {new Date(entry.created_at).toLocaleString()}
          </span>
        </li>
      ))}
    </ol>
  )
}
