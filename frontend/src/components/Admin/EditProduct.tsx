import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import {
  AdminCatalogService,
  CatalogService,
  type ProductAdmin,
} from "@/client"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import useCustomToast from "@/hooks/useCustomToast"

interface EditProductProps {
  product: ProductAdmin
}

function errorDetail(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })
    ?.response?.data?.detail
  if (typeof detail === "string") return detail
  return null
}

const EditProduct = ({ product }: EditProductProps) => {
  const [isOpen, setIsOpen] = useState(false)
  const [name, setName] = useState(product.name)
  const [description, setDescription] = useState(product.description)
  const [price, setPrice] = useState((product.price_cents / 100).toFixed(2))
  const [categoryId, setCategoryId] = useState(product.category_id)
  const [imageUrl, setImageUrl] = useState(product.image_url ?? "")
  const [isActive, setIsActive] = useState(product.is_active)
  const [problem, setProblem] = useState<string | null>(null)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await CatalogService.readCategories()).data,
    enabled: isOpen,
  })
  const categories = categoriesQuery.data?.data ?? []

  const parsedPrice = Number(price)
  const priceIsValid =
    price.trim() !== "" && Number.isFinite(parsedPrice) && parsedPrice >= 0
  const nameIsValid = name.trim().length > 0 && name.trim().length <= 200
  const descriptionIsValid = description.trim().length > 0
  const canSave =
    nameIsValid && descriptionIsValid && priceIsValid && categoryId !== ""

  const mutation = useMutation({
    mutationFn: () =>
      AdminCatalogService.catalogUpdateProduct({
        path: { product_id: product.id },
        body: {
          name: name.trim(),
          description: description.trim(),
          price_cents: Math.round(parsedPrice * 100),
          category_id: categoryId,
          image_url: imageUrl.trim() === "" ? null : imageUrl.trim(),
          is_active: isActive,
        },
      }),
    onSuccess: () => {
      setProblem(null)
      showSuccessToast("Product updated")
      void queryClient.invalidateQueries({ queryKey: ["admin-products"] })
      void queryClient.invalidateQueries({ queryKey: ["products"] })
      void queryClient.invalidateQueries({
        queryKey: ["product", product.slug],
      })
      setIsOpen(false)
    },
    onError: (error) => {
      const detail = errorDetail(error)
      if (detail) {
        setProblem(detail)
        return
      }
      showErrorToast("The product could not be saved")
    },
  })

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>
        <Button type="button" variant="outline" size="sm">
          Edit
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Edit product</DialogTitle>
          <DialogDescription>
            The slug stays fixed: changing it would break existing links to the
            product page.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-1">
            <Label htmlFor="edit-product-slug">Slug</Label>
            <Input
              id="edit-product-slug"
              value={product.slug}
              readOnly
              className="font-mono"
            />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="edit-product-name">Name</Label>
            <Input
              id="edit-product-name"
              value={name}
              maxLength={200}
              aria-invalid={!nameIsValid}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="edit-product-description">Description</Label>
            <Input
              id="edit-product-description"
              value={description}
              aria-invalid={!descriptionIsValid}
              onChange={(event) => setDescription(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="edit-product-price">Price (EUR)</Label>
            <Input
              id="edit-product-price"
              value={price}
              inputMode="decimal"
              aria-invalid={!priceIsValid}
              onChange={(event) => setPrice(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="edit-product-image">Image URL</Label>
            <Input
              id="edit-product-image"
              value={imageUrl}
              placeholder="https://…"
              onChange={(event) => setImageUrl(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="edit-product-category">Category</Label>
            <Select value={categoryId} onValueChange={setCategoryId}>
              <SelectTrigger id="edit-product-category">
                <SelectValue placeholder="Choose a category" />
              </SelectTrigger>
              <SelectContent>
                {categories.map((category) => (
                  <SelectItem key={category.id} value={category.id}>
                    {category.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex items-center gap-2">
            <Checkbox
              id="edit-product-active"
              checked={isActive}
              onCheckedChange={(checked) => setIsActive(checked === true)}
            />
            <Label htmlFor="edit-product-active" className="font-normal">
              Active in the storefront
            </Label>
          </div>

          {problem ? (
            <Alert variant="destructive">
              <AlertTitle>The product was not saved</AlertTitle>
              <AlertDescription>{problem}</AlertDescription>
            </Alert>
          ) : null}
        </div>

        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline" disabled={mutation.isPending}>
              Cancel
            </Button>
          </DialogClose>
          <LoadingButton
            type="button"
            loading={mutation.isPending}
            disabled={!canSave}
            onClick={() => mutation.mutate()}
          >
            Save changes
          </LoadingButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export default EditProduct
