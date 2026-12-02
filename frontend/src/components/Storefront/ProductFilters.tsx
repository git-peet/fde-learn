import { X } from "lucide-react"

import type { CategoryPublic, ProductSort } from "@/client"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

export interface ProductFiltersValue {
  category: string
  q: string
  minPrice: string
  maxPrice: string
  inStock: boolean
  sort: ProductSort
}

interface ProductFiltersProps {
  categories: CategoryPublic[]
  value: ProductFiltersValue
  onChange: (patch: Partial<ProductFiltersValue>) => void
  onSearchSubmit: () => void
  onClear: () => void
}

const ALL_CATEGORIES = "all"

export default function ProductFilters({
  categories,
  value,
  onChange,
  onSearchSubmit,
  onClear,
}: ProductFiltersProps) {
  return (
    <form
      className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6"
      aria-label="Product filters"
      onSubmit={(event) => {
        event.preventDefault()
        onSearchSubmit()
      }}
    >
      <div className="grid gap-2">
        <Label htmlFor="filter-search">Search</Label>
        <div className="flex gap-2">
          <Input
            id="filter-search"
            type="search"
            placeholder="Coffee, grinder, filters…"
            value={value.q}
            onChange={(event) => onChange({ q: event.target.value })}
          />
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </div>
      </div>

      <div className="grid gap-2">
        <Label htmlFor="filter-category">Category</Label>
        <Select
          value={value.category || ALL_CATEGORIES}
          onValueChange={(next) =>
            onChange({ category: next === ALL_CATEGORIES ? "" : next })
          }
        >
          <SelectTrigger id="filter-category">
            <SelectValue placeholder="All categories" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL_CATEGORIES}>All categories</SelectItem>
            {categories.map((category) => (
              <SelectItem key={category.id} value={category.slug}>
                {category.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="grid gap-2">
        <Label htmlFor="filter-min-price">Min price (EUR)</Label>
        <Input
          id="filter-min-price"
          type="number"
          min="0"
          step="0.01"
          inputMode="decimal"
          placeholder="0.00"
          value={value.minPrice}
          onChange={(event) => onChange({ minPrice: event.target.value })}
        />
      </div>

      <div className="grid gap-2">
        <Label htmlFor="filter-max-price">Max price (EUR)</Label>
        <Input
          id="filter-max-price"
          type="number"
          min="0"
          step="0.01"
          inputMode="decimal"
          placeholder="400.00"
          value={value.maxPrice}
          onChange={(event) => onChange({ maxPrice: event.target.value })}
        />
      </div>

      <div className="grid gap-2">
        <Label htmlFor="filter-sort">Sort by</Label>
        <Select
          value={value.sort}
          onValueChange={(next) => onChange({ sort: next as ProductSort })}
        >
          <SelectTrigger id="filter-sort">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="newest">Newest</SelectItem>
            <SelectItem value="price_asc">Price: low to high</SelectItem>
            <SelectItem value="price_desc">Price: high to low</SelectItem>
            <SelectItem value="name_asc">Name: A to Z</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <div className="flex flex-col justify-end gap-3 sm:col-span-2 lg:col-span-1">
        <div className="flex items-center gap-2">
          <Checkbox
            id="filter-in-stock"
            checked={value.inStock}
            onCheckedChange={(checked) =>
              onChange({ inStock: checked === true })
            }
          />
          <Label htmlFor="filter-in-stock" className="font-normal">
            In stock only
          </Label>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={onClear}>
          <X className="mr-1 h-4 w-4" aria-hidden="true" />
          Clear filters
        </Button>
      </div>
    </form>
  )
}
