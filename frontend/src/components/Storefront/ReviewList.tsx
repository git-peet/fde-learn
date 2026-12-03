import type { ReviewPublic } from "@/client"

interface ReviewListProps {
  reviews: ReviewPublic[]
}

export default function ReviewList({ reviews }: ReviewListProps) {
  if (reviews.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No reviews yet. Reviews appear here after a delivered order.
      </p>
    )
  }

  return (
    <ul aria-label="Reviews" className="flex flex-col gap-4">
      {reviews.map((review) => (
        <li key={review.id} className="flex flex-col gap-1 border-b pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">{review.author_name}</span>
            {review.demo ? (
              <span className="rounded border px-1.5 text-xs text-muted-foreground">
                Demo review
              </span>
            ) : null}
            <span
              className="text-sm tracking-tight"
              role="img"
              aria-label={`${review.rating} out of 5`}
            >
              {"★".repeat(review.rating)}
              {"☆".repeat(5 - review.rating)}
            </span>
            <span className="text-xs text-muted-foreground">
              {new Date(review.created_at).toLocaleDateString()}
            </span>
          </div>
          <p className="text-sm">{review.body}</p>
        </li>
      ))}
    </ul>
  )
}
