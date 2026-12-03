import { expect, type Page } from "@playwright/test"

export async function signUpNewUser(
  page: Page,
  name: string,
  email: string,
  password: string,
) {
  await page.goto("/signup")
  await expect(page.getByTestId("full-name-input")).toBeVisible({
    timeout: 20_000,
  })

  await page.getByTestId("full-name-input").fill(name)
  await page.getByTestId("email-input").fill(email)
  await page.getByTestId("password-input").fill(password)
  await page.getByTestId("confirm-password-input").fill(password)
  await page.getByRole("button", { name: "Sign Up" }).click()
  await page.goto("/login")
}

export async function logInUser(page: Page, email: string, password: string) {
  await page.goto("/login")
  // The dev server compiles /login on first visit; under parallel workers that
  // can take several seconds, so give the form a realistic budget.
  const emailInput = page.getByTestId("email-input")
  try {
    await expect(emailInput).toBeVisible({ timeout: 20_000 })
  } catch {
    await page.goto("/login")
    await expect(emailInput).toBeVisible({ timeout: 20_000 })
  }

  await emailInput.fill(email)
  await page.getByTestId("password-input").fill(password)
  await page.getByRole("button", { name: "Log In" }).click()
  await page.waitForURL("/", { timeout: 30_000 })
  await expect(
    page.getByRole("heading", { name: /Coffee and brewing equipment/i }),
  ).toBeVisible({ timeout: 20_000 })
}

export async function logOutUser(page: Page) {
  await page.getByTestId("user-menu").click()
  await page.getByRole("menuitem", { name: "Log out" }).click()
  await page.goto("/login")
}
