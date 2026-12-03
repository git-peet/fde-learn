import { useMutation, useQueryClient } from "@tanstack/react-query"
import type { ColumnDef } from "@tanstack/react-table"

import { AdminCatalogService, type ProductAdmin } from "@/client"
import type { DataTableFeatures } from "@/components/Common/DataTable"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import useCustomToast from "@/hooks/useCustomToast"
import AdjustStock from "./AdjustStock"
import DeleteProduct from "./DeleteProduct"
import EditProduct from "./EditProduct"

function ToggleActive({ product }: { product: ProductAdmin }) {
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const toggle = useMutation({
    mutationFn: () =>
      AdminCatalogService.catalogUpdateProduct({
        path: { product_id: product.id },
        body: { is_active: !product.is_active },
      }),
    onSuccess: () => {
      showSuccessToast(
        product.is_active ? "Product deactivated" : "Product reactivated",
      )
      void queryClient.invalidateQueries({ queryKey: ["admin-products"] })
      void queryClient.invalidateQueries({ queryKey: ["products"] })
      void queryClient.invalidateQueries({
        queryKey: ["product", product.slug],
      })
    },
    onError: () => showErrorToast("The product could not be updated"),
  })

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      aria-label={`${product.is_active ? "Deactivate" : "Reactivate"} ${product.name}`}
      disabled={toggle.isPending}
      onClick={() => toggle.mutate()}
    >
      {product.is_active ? "Deactivate" : "Reactivate"}
    </Button>
  )
}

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
      <div className="flex flex-wrap justify-end gap-2">
        <EditProduct product={row.original} />
        <AdjustStock product={row.original} />
        <ToggleActive product={row.original} />
        <DeleteProduct product={row.original} />
      </div>
    ),
  },
]
