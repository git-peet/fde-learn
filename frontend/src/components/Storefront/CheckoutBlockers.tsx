import { Link } from "@tanstack/react-router"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"

interface CheckoutBlockersProps {
  /** One plain-language sentence per unmet condition. */
  problems: string[]
  /** Stock conflicts are shown as an error and add a link back to the cart. */
  hasStockConflict: boolean
}

/**
 * Renders only while the pay button is disabled, so a disabled button always
 * has a visible reason next to it.
 */
export default function CheckoutBlockers({
  problems,
  hasStockConflict,
}: CheckoutBlockersProps) {
  if (problems.length === 0) {
    return null
  }

  return (
    <Alert
      variant={hasStockConflict ? "destructive" : "default"}
      role="alert"
      aria-live="polite"
    >
      <AlertTitle>Before you can pay</AlertTitle>
      <AlertDescription>
        <ul className="list-disc pl-5">
          {problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
        {hasStockConflict ? (
          <Button asChild variant="outline" size="sm" className="mt-3">
            <Link to="/cart">Back to cart</Link>
          </Button>
        ) : null}
      </AlertDescription>
    </Alert>
  )
}
