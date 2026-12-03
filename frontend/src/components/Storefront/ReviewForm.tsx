import { useState } from "react"

import { type ReviewPublic, ReviewsService } from "@/client"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useAppMutation } from "@/hooks/useAppMutation"

interface ReviewFormProps {
  orderItemId: string
  productId: string
  existing?: ReviewPublic
}

export default function ReviewForm({
  orderItemId,
  productId,
  existing,
}: ReviewFormProps) {
  const [rating, setRating] = useState(String(existing?.rating ?? 5))
  const [body, setBody] = useState(existing?.body ?? "")
  const [isOpen, setIsOpen] = useState(false)
  const trimmed = body.trim()
  const canSave = trimmed.length > 0 && trimmed.length <= 2000

  const save = useAppMutation({
    mutationFn: () =>
      existing
        ? ReviewsService.editReview({
            path: { review_id: existing.id },
            body: { rating: Number(rating), body: trimmed },
          })
        : ReviewsService.createReview({
            body: {
              order_item_id: orderItemId,
              rating: Number(rating),
              body: trimmed,
            },
          }),
    successMessage: existing ? "Review updated" : "Review saved",
    invalidate: [["reviews", "mine"], ["product", productId], ["products"]],
    fallbackMessage: "The review could not be saved",
    onSuccess: () => setIsOpen(false),
  })

  if (existing?.hidden_at) {
    return (
      <p className="text-sm text-muted-foreground">
        Your review is hidden by the shop and is not shown publicly.
      </p>
    )
  }

  if (!isOpen) {
    return (
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => setIsOpen(true)}
      >
        {existing ? "Edit your review" : "Write a review"}
      </Button>
    )
  }

  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        if (canSave) save.mutate(undefined)
      }}
    >
      <Label htmlFor={`review-rating-${orderItemId}`}>Rating</Label>
      <Select value={rating} onValueChange={setRating}>
        <SelectTrigger id={`review-rating-${orderItemId}`} className="sm:w-40">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {[5, 4, 3, 2, 1].map((value) => (
            <SelectItem key={value} value={String(value)}>
              {value} {value === 1 ? "star" : "stars"}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Label htmlFor={`review-body-${orderItemId}`}>Your review</Label>
      <textarea
        id={`review-body-${orderItemId}`}
        className="min-h-24 rounded-md border p-2 text-sm"
        value={body}
        maxLength={2000}
        onChange={(event) => setBody(event.target.value)}
      />
      <div className="flex gap-2">
        <Button type="submit" disabled={!canSave || save.isPending}>
          Save review
        </Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => setIsOpen(false)}
        >
          Cancel
        </Button>
      </div>
    </form>
  )
}
