import { errorMessage } from "@/lib/errors"

export const handleError = function (this: (msg: string) => void, err: Error) {
  this(errorMessage(err, "Something went wrong."))
}

export const getInitials = (name: string): string => {
  return name
    .split(" ")
    .slice(0, 2)
    .map((word) => word[0])
    .join("")
    .toUpperCase()
}
