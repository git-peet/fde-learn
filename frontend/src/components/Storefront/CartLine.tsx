import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import { Minus, Plus, Trash2 } from "lucide-react"

import { type CartItemPublic, CartService } from "@/client"
import { formatPriceCents } from "@/components/Storefront/ProductCard"
import { Button } from "@/components/ui/button"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

interface CartLineProps {
  item: CartItemPublic
}

export default function CartLine({ item }: CartLineProps) {
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["cart"] })
  }

  const setQuantity = useMutation({
    mutationFn: (quantity: number) =>
      CartService.updateCartItem({
        path: { item_id: item.id },
        body: { quantity },
      }),
    onSuccess: () => {
      showSuccessToast("Cart updated")
      invalidate()
    },
    onError: handleError.bind(showErrorToast),
  })

  const remove = useMutation({
    mutationFn: () =>
      CartService.deleteCartItem({ path: { item_id: item.id } }),
    onSuccess: () => {
      showSuccessToast("Item removed")
      invalidate()
    },
    onError: handleError.bind(showErrorToast),
  })

  const pending = setQuantity.isPending || remove.isPending
  const canDecrease = item.quantity > 1 && !pending
  // Never offer a quantity the shop cannot supply. An existing line that is
  // already above stock keeps its quantity: the checkout explains the conflict
  // instead of silently rewriting the shopper's cart.
  const maxQuantity = Math.min(99, item.stock_qty)
  const atStockLimit = item.quantity >= maxQuantity

  return (
    <div className="flex flex-col gap-3 border-b py-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex flex-col">
        <Link
          to="/products/$slug"
          params={{ slug: item.slug }}
          className="font-medium hover:underline"
        >
          {item.name}
        </Link>
        <span className="text-sm text-muted-foreground">
          {formatPriceCents(item.unit_price_cents)} each
          {item.stock_qty <= item.quantity
            ? ` — only ${item.stock_qty} in stock`
            : ""}
        </span>
      </div>

      <div className="flex items-center gap-4">
        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label={`Decrease quantity of ${item.name}`}
            disabled={!canDecrease}
            onClick={() => setQuantity.mutate(item.quantity - 1)}
          >
            <Minus className="h-4 w-4" aria-hidden="true" />
          </Button>
          <span className="w-10 text-center tabular-nums" aria-live="polite">
            {item.quantity}
          </span>
          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label={`Increase quantity of ${item.name}`}
            disabled={pending || atStockLimit}
            onClick={() => setQuantity.mutate(item.quantity + 1)}
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>

        <span className="w-20 text-right font-medium tabular-nums">
          {formatPriceCents(item.line_total_cents)}
        </span>

        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={`Remove ${item.name}`}
          disabled={pending}
          onClick={() => remove.mutate()}
        >
          <Trash2 className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  )
}
