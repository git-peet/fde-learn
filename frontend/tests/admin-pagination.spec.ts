import { expect, test } from "@playwright/test"

test("a page deep link renders that page", async ({ page }) => {
  await page.goto("/admin/products?page=3&pageSize=10")

  await expect(page.getByText(/Showing 21 to \d+ of \d+ entries/)).toBeVisible()
  await expect(page.getByText("No results found.")).toHaveCount(0)
})

test("an out-of-range page clamps to the last page", async ({ page }) => {
  await page.goto("/admin/products?page=99&pageSize=10")

  // The exact last page depends on products other specs create concurrently,
  // so assert the clamp happened and no empty page is shown.
  await expect(page).not.toHaveURL(/page=99/)
  await expect(
    page.getByText(/Showing \d+ to \d+ of \d+ entries/),
  ).toBeVisible()
  await expect(page.getByText("No results found.")).toHaveCount(0)
})

test("an action keeps the current page", async ({ page }) => {
  await page.goto("/admin/products?page=3&pageSize=10")
  await expect(page.getByText(/Showing 21 to \d+ of \d+ entries/)).toBeVisible()

  const toggle = page.getByRole("button", { name: /^Deactivate / }).first()
  await toggle.click()
  await expect(page.getByText("Product deactivated")).toBeVisible()

  // The old bug reset the table to page one on every invalidation.
  await expect(page).toHaveURL(/page=3/)
  await expect(page.getByText(/Showing 21 to \d+ of \d+ entries/)).toBeVisible()

  // Restore the seeded product so other specs see the original catalogue.
  const reactivate = page.getByRole("button", { name: /^Reactivate / }).first()
  await reactivate.click()
  await expect(page.getByText("Product reactivated")).toBeVisible()
})

test("the orders page maps to the right skip", async ({ page }) => {
  const requests: string[] = []
  page.on("request", (request) => {
    if (request.url().includes("/api/v1/admin/orders")) {
      requests.push(request.url())
    }
  })

  await page.goto("/admin/orders?page=3")

  await expect
    .poll(() => requests.some((url) => url.includes("skip=100")))
    .toBe(true)
  expect(requests.some((url) => url.includes("limit=50"))).toBe(true)
})

test("changing the status filter returns to the first page", async ({
  page,
}) => {
  await page.goto("/admin/orders?page=3")
  await expect(page.getByText("Page 3")).toBeVisible()

  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "paid", exact: true }).click()

  await expect(page.getByText("Page 1")).toBeVisible()
  await expect(page).toHaveURL(/page=1/)
})

test("the events page requests the next slice", async ({ page }) => {
  const requests: string[] = []
  page.on("request", (request) => {
    if (request.url().includes("/api/v1/admin/audit")) {
      requests.push(request.url())
    }
  })

  await page.goto("/admin/events?page=2")

  await expect
    .poll(() => requests.some((url) => url.includes("skip=50")))
    .toBe(true)
  await expect(page.getByText("Page 2")).toBeVisible()
  await expect(page.getByRole("button", { name: "Newer" })).toBeEnabled()
})
