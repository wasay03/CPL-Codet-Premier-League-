import { expect, test, type Browser, type Page } from "@playwright/test";

/**
 * Browser smoke test: a player registers on the public form, the admin approves them into a
 * category, then the admin and owners run one bid-and-sell cycle on that player.
 * Needs a fresh database (no players, auction not started) and seed passwords already changed or
 * REQUIRE_PASSWORD_CHANGE=false. Run: E2E_BASE_URL=http://127.0.0.1:8000 npx playwright test
 */
const PW: Record<string, string> = {
  admin: process.env.ADMIN_PASSWORD ?? "cpl-admin",
  owner1: process.env.OWNER1_PASSWORD ?? "cpl-owner1",
  owner2: process.env.OWNER2_PASSWORD ?? "cpl-owner2",
  owner3: process.env.OWNER3_PASSWORD ?? "cpl-owner3",
};
const SHOTS = process.env.E2E_SHOTS;

async function signIn(browser: Browser, user: string, viewport = { width: 1400, height: 900 }, league = "football"): Promise<Page> {
  const page = await (await browser.newContext({ viewport })).newPage();
  page.on("dialog", (d) => d.accept());
  await page.goto(`/${league}/login`);
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(PW[user]);
  await page.getByRole("button", { name: "Enter the room" }).click();
  await expect(page).toHaveURL(/\/room/);
  return page;
}

test("the index page offers both leagues, and old links go to cricket", async ({ browser }) => {
  const page = await (await browser.newContext({ viewport: { width: 1300, height: 900 } })).newPage();
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Codet Premier League" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Codet Football League" })).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/0-index.png`, fullPage: true });
  await page.goto("/login");
  await expect(page).toHaveURL(/\/cricket\/login$/);
  await expect(page.getByText("Sign in to enter the Codet Premier League auction room.")).toBeVisible();
  const cricket = await signIn(browser, "owner1", undefined, "cricket");
  await expect(cricket.getByText("Codet Premier League").first()).toBeVisible();
  await cricket.goto("/cricket/players");
  await expect(cricket.getByText("41 players in the pool")).toBeVisible();
});

test("a registered player is approved, auctioned and sold", async ({ browser }) => {
  const admin = await signIn(browser, "admin");

  // Registration starts closed; the admin opens it.
  await admin.goto("/football/admin/registrations");
  await admin.getByRole("button", { name: "Open registration" }).click();
  await expect(admin.getByText("Registration is open")).toBeVisible();

  // A player signs up on a phone, without logging in.
  const player = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await player.goto("/football/register");
  await player.getByLabel("Full name").fill("Sami Khan");
  await player.getByLabel("Email").fill("sami.e2e@example.com");
  await player.getByRole("button", { name: /Forward/ }).click();
  await player.getByLabel(/About you/).fill("Quick striker, left foot. Can keep goal in a pinch.");
  if (SHOTS) await player.screenshot({ path: `${SHOTS}/0-register.png`, fullPage: true });
  await player.getByRole("button", { name: "Register" }).click();
  await expect(player.getByText("Thanks, Sami!")).toBeVisible();

  // The admin approves the sign-up into Platinum.
  await admin.reload();
  await expect(admin.getByText("Sami Khan")).toBeVisible();
  await admin.getByRole("combobox").last().selectOption({ label: "Platinum" });
  await admin.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(admin.getByRole("button", { name: /Approved · 1/ })).toBeVisible();
  if (SHOTS) await admin.screenshot({ path: `${SHOTS}/0-registrations.png`, fullPage: true });
  await admin.goto("/football/room");

  const o1 = await signIn(browser, "owner1", { width: 390, height: 844 });
  const o2 = await signIn(browser, "owner2");
  await signIn(browser, "owner3");

  await expect(admin.getByText("The room is open")).toBeVisible();
  if (SHOTS) await admin.screenshot({ path: `${SHOTS}/1-admin-idle.png` });

  await admin.getByRole("button", { name: "Start auction" }).click();
  await admin.getByRole("button", { name: "Next player" }).click();
  await expect(o1.getByText("Sami Khan").first()).toBeVisible();
  await expect(o1.getByRole("button", { name: /Bid Rs 20M/ })).toBeEnabled();

  await o1.getByRole("button", { name: /Bid Rs 20M/ }).click();
  await expect(o2.getByRole("button", { name: /Bid Rs 22M/ })).toBeEnabled();
  await expect(o1.getByText("You hold the high bid")).toBeVisible();
  if (SHOTS) await o1.screenshot({ path: `${SHOTS}/2-owner1-mobile.png` });

  await o2.getByRole("button", { name: /Bid Rs 22M/ }).click();
  await expect(admin.locator("text=Leading").first()).toBeVisible();
  if (SHOTS) await admin.screenshot({ path: `${SHOTS}/3-admin-live.png` });
  if (SHOTS) await o2.screenshot({ path: `${SHOTS}/4-owner2.png` });

  await admin.getByRole("button", { name: "Hammer now" }).click();
  await expect(o1.getByText("SOLD", { exact: true })).toBeVisible();
  if (SHOTS) await o1.screenshot({ path: `${SHOTS}/5-sold.png` });

  await o1.waitForTimeout(3500);
  await o1.goto("/football/teams");
  await expect(o1.getByText(/128M/).first()).toBeVisible(); // Rs 150M purse - Rs 22M
  if (SHOTS) await admin.goto("/football/admin/rules");
  if (SHOTS) await admin.screenshot({ path: `${SHOTS}/6-rules.png`, fullPage: true });
  if (SHOTS) await admin.goto("/football/players");
  if (SHOTS) await admin.screenshot({ path: `${SHOTS}/7-players.png` });
});
