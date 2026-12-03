interface RatingSummaryProps {
  average: number | null | undefined
  count: number
}

function stars(average: number): string {
  const filled = Math.round(average)
  return "★".repeat(filled) + "☆".repeat(5 - filled)
}

export default function RatingSummary({ average, count }: RatingSummaryProps) {
  if (!count || average === null || average === undefined) {
    return <p className="text-sm text-muted-foreground">No reviews yet.</p>
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span
        className="text-lg tracking-tight text-foreground"
        role="img"
        aria-label={`Rated ${average} out of 5 from ${count} reviews`}
      >
        {stars(average)}
      </span>
      <span className="text-sm font-medium tabular-nums">
        {average.toFixed(1)} out of 5
      </span>
      <span className="text-sm text-muted-foreground">
        {count === 1 ? "1 review" : `${count} reviews`}
      </span>
    </div>
  )
}
