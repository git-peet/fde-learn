import type { ColumnDef } from "@tanstack/react-table"

import type { ProductAdmin } from "@/client"
import type { DataTableFeatures } from "@/components/Common/DataTable"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Badge } from "@/components/ui/badge"
import AdjustStock from "./AdjustStock"

export const productColumns: ColumnDef<DataTableFeatures, ProductAdmin>[] = [
  {
    accessorKey: "name",
    header: "Product",
    cell: ({ row }) => (
      <div className="flex flex-col">
        <span className="font-medium">{row.original.name}</span>
        <span className="text-xs text-muted-foreground">
          {row.original.slug}
        </span>
      </div>
    ),
  },
  {
    accessorKey: "price_cents",
    header: "Price",
    cell: ({ row }) => (
      <span className="tabular-nums">
        {formatPriceCents(row.original.price_cents)}
      </span>
    ),
  },
  {
    accessorKey: "stock_qty",
    header: "Stock",
    cell: ({ row }) => (
      <span className="tabular-nums">{row.original.stock_qty}</span>
    ),
  },
  {
    accessorKey: "is_active",
    header: "Status",
    cell: ({ row }) => (
      <Badge variant={row.original.is_active ? "outline" : "secondary"}>
        {row.original.is_active ? "Active" : "Inactive"}
      </Badge>
    ),
  },
  {
    id: "actions",
    header: () => <span className="sr-only">Actions</span>,
    cell: ({ row }) => (
      <div className="flex justify-end">
        <AdjustStock product={row.original} />
      </div>
    ),
  },
]
