import { Link } from "@tanstack/react-router"

import type { ProductPublic } from "@/client"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader } from "@/components/ui/card"

/** Format integer cents as a euro amount without relying on a locale. */
export function formatPriceCents(priceCents: number): string {
  return `€${(priceCents / 100).toFixed(2)}`
}

export function stockLabel(stockQty: number): {
  label: string
  variant: "destructive" | "secondary" | "outline"
} {
  if (stockQty <= 0) {
    return { label: "Out of stock", variant: "destructive" }
  }
  if (stockQty <= 5) {
    return { label: `Only ${stockQty} left`, variant: "secondary" }
  }
  return { label: "In stock", variant: "outline" }
}

function initials(name: string): string {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0]?.toUpperCase() ?? "")
    .join("")
}

interface ProductCardProps {
  product: ProductPublic
}

export default function ProductCard({ product }: ProductCardProps) {
  const stock = stockLabel(product.stock_qty)

  return (
    <Card className="h-full overflow-hidden pt-0 transition-shadow hover:shadow-md">
      {/* Seeded products have no images yet, so the card uses a stable placeholder. */}
      <div
        aria-hidden="true"
        className="flex h-36 items-center justify-center bg-linear-to-br from-amber-100 via-amber-200 to-amber-300 dark:from-amber-950 dark:via-amber-900 dark:to-amber-800"
      >
        <span className="text-3xl font-semibold tracking-wide text-amber-900/70 dark:text-amber-100/80">
          {initials(product.name)}
        </span>
      </div>
      <CardHeader>
        <div className="flex items-start justify-between gap-3">
          <Link
            to="/products/$slug"
            params={{ slug: product.slug }}
            className="font-semibold leading-snug hover:underline"
          >
            {product.name}
          </Link>
          <Badge variant={stock.variant}>{stock.label}</Badge>
        </div>
      </CardHeader>
      <CardContent>
        <p className="line-clamp-3 text-sm text-muted-foreground">
          {product.description}
        </p>
        <p className="mt-4 text-lg font-semibold">
          {formatPriceCents(product.price_cents)}
        </p>
      </CardContent>
    </Card>
  )
}
