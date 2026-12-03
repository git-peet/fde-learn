import { Badge } from "@/components/ui/badge"

const LABELS: Record<string, string> = {
  pending: "Payment pending",
  paid: "Paid",
  shipped: "Shipped",
  delivered: "Delivered",
  cancelled: "Cancelled",
  refund_requested: "Refund under review",
  refunded: "Refunded",
}

function variantFor(status: string): "outline" | "secondary" | "destructive" {
  if (status === "cancelled") return "destructive"
  if (status === "pending" || status === "refund_requested") return "secondary"
  return "outline"
}

interface OrderStatusBadgeProps {
  status: string
}

export default function OrderStatusBadge({ status }: OrderStatusBadgeProps) {
  return (
    <Badge variant={variantFor(status)} aria-label={`Order status ${status}`}>
      {LABELS[status] ?? status}
    </Badge>
  )
}
