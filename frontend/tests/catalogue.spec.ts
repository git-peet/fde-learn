import { expect, test } from "@playwright/test"

// The storefront is public, so these tests never reuse the signed-in state.
test.use({ storageState: { cookies: [], origins: [] } })

const SEEDED_PRODUCT = "Colombia Huila Washed 250 g"
const SEEDED_DETAIL = "Ethiopia Guji Natural 250 g"
const SEEDED_OUT_OF_STOCK = "Decaf Espresso Blend 250 g"
const SEEDED_CHEAPEST = "V60 02 Paper Filters (100)"
const SEEDED_GRINDER = "Electric Grinder Pro"

test("home page shows the hero, categories and featured products", async ({
  page,
}) => {
  await page.goto("/")

  await expect(
    page.getByRole("heading", { name: /Coffee and brewing equipment/i }),
  ).toBeVisible()
  await expect(
    page.getByRole("heading", { name: "Shop by category" }),
  ).toBeVisible()
  await expect(page.getByRole("link", { name: "Grinders" })).toBeVisible()
  await expect(page.locator("main a[href^='/products/']")).toHaveCount(3)
})

test("category filter narrows the product list", async ({ page }) => {
  await page.goto("/products?sort=name_asc&page=1")

  await expect(page.getByText(SEEDED_PRODUCT).first()).toBeVisible()

  await page.getByLabel("Category").click()
  await page.getByRole("option", { name: "Grinders" }).click()

  await expect(page.getByText(SEEDED_GRINDER).first()).toBeVisible()
  await expect(page.getByText(SEEDED_PRODUCT)).toHaveCount(0)
  await expect(page).toHaveURL(/category=grinders/)
})

test("price and stock filters are applied by the API", async ({ page }) => {
  await page.goto("/products?sort=price_asc&page=1")

  await page.getByLabel("Max price (EUR)").fill("5")
  await page.getByRole("button", { name: "Search" }).click()

  await expect(page.getByText(SEEDED_CHEAPEST).first()).toBeVisible()
  await expect(page.getByText(SEEDED_GRINDER)).toHaveCount(0)

  await page.goto("/products?sort=name_asc&page=1")
  await expect(page.getByText(SEEDED_OUT_OF_STOCK).first()).toBeVisible()

  await page.getByLabel("In stock only").check()

  await expect(page.getByText(SEEDED_PRODUCT).first()).toBeVisible()
  await expect(page.getByText(SEEDED_OUT_OF_STOCK)).toHaveCount(0)
})

test("search finds a product and reports an empty result", async ({ page }) => {
  await page.goto("/products?sort=name_asc&page=1")

  await page.getByLabel("Search").fill("huila")
  await page.getByRole("button", { name: "Search" }).click()

  await expect(page.getByText(SEEDED_PRODUCT).first()).toBeVisible()

  await page.getByLabel("Search").fill("nothing-matches-this")
  await page.getByRole("button", { name: "Search" }).click()

  await expect(page.getByText(/No products match these filters/i)).toBeVisible()
})

test("sorting by price puts the cheapest product first", async ({ page }) => {
  await page.goto("/products")

  await page.getByLabel("Sort by").click()
  await page.getByRole("option", { name: "Price: low to high" }).click()

  await expect(
    page.getByText("1 product").or(page.getByText(/\d+ products/)),
  ).toBeVisible()
  const firstCard = page.locator("main a[href^='/products/']").first()
  await expect(firstCard).toHaveText(SEEDED_CHEAPEST)
})

test("pagination moves between pages", async ({ page }) => {
  await page.goto("/products")

  await expect(page.getByText(/Page 1 of \d+/)).toBeVisible()
  await page.getByRole("button", { name: "Next" }).click()

  await expect(page.getByText(/Page 2 of \d+/)).toBeVisible()
  await expect(page).toHaveURL(/page=2/)
})

test("product detail shows price, stock and description", async ({ page }) => {
  await page.goto("/products/ethiopia-guji-natural-250g")

  await expect(
    page.getByRole("heading", { name: SEEDED_DETAIL, level: 1 }),
  ).toBeVisible()
  await expect(page.getByText("€18.90")).toBeVisible()
  await expect(page.getByText("In stock")).toBeVisible()
  await expect(page.getByText(/Grown in the Guji zone/)).toBeVisible()
})

test("unknown product slug shows the not-found state", async ({ page }) => {
  await page.goto("/products/does-not-exist")

  await expect(
    page.getByRole("heading", { name: "Product not found" }),
  ).toBeVisible()
})

test("filters survive a page reload because they live in the URL", async ({
  page,
}) => {
  await page.goto("/products?category=grinders&sort=newest&page=1")
  await page.reload()

  await expect(page.getByLabel("Category")).toHaveText("Grinders")
  await expect(page.getByText(SEEDED_GRINDER).first()).toBeVisible()
})

test("the storefront does not scroll sideways at phone width", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto("/products")

  const overflows = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1,
  )
  expect(overflows).toBe(false)
})

test("filtering from a later page returns to the first page", async ({
  page,
}) => {
  await page.goto("/products?page=3")
  await expect(page.getByText(/Page 3 of \d+/)).toBeVisible()

  await page.getByLabel("Category").click()
  await page.getByRole("option", { name: "Grinders" }).click()

  await expect(page).toHaveURL(/page=1/)
  await expect(page.getByText(SEEDED_GRINDER).first()).toBeVisible()
})

test("a page deep link renders that page", async ({ page }) => {
  await page.goto("/products?page=2")

  await expect(page.getByText(/Page 2 of \d+/)).toBeVisible()
  await expect(page.getByText(/products$/).first()).toBeVisible()
})

test("the browser back button restores the previous page", async ({ page }) => {
  await page.goto("/products")
  await expect(page.getByText(/Page 1 of \d+/)).toBeVisible()

  await page.getByRole("button", { name: "Next" }).click()
  await expect(page.getByText(/Page 2 of \d+/)).toBeVisible()

  await page.goBack()
  await expect(page.getByText(/Page 1 of \d+/)).toBeVisible()
})

test("an out-of-range page clamps to the last page", async ({ page }) => {
  await page.goto("/products?page=99")

  // The true page count depends on products other specs create concurrently,
  // so assert the clamp happened rather than an exact last page number.
  await expect(page.getByText(/^Page \d+ of \d+$/)).toBeVisible()
  await expect(page).not.toHaveURL(/page=99/)
  await expect(page.getByText(/No products match these filters/)).toHaveCount(0)
})

test("the page size can come from the URL", async ({ page }) => {
  await page.goto("/products?pageSize=24")

  await expect(page.getByText(/Page 1 of \d+/)).toBeVisible()
  await expect(page.getByLabel("Products per page")).toBeVisible()
})
