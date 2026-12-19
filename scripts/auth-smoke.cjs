// Run against disposable seeded local databases and the private development outbox only.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { randomUUID } = require("node:crypto");
const base = "http://localhost:3000",
  outbox = "backend/.outbox";
const instructor = randomUUID() + "@example.com",
  student = randomUUID() + "@example.com",
  pwd = "Gear-demo-2026!";
async function run() {
  assert.equal(process.env.LOCAL_AUTH_SMOKE, "1");
  const health = await fetch("http://localhost:8000/health");
  assert.equal(
    health.headers.get("x-local-outbox"),
    "enabled",
    "Start API with development provider",
  );
  const b = await chromium.launch();
  try {
    const desktop = { width: 1366, height: 850 },
      phone = { width: 375, height: 812 };
    const p = await b.newPage({ viewport: desktop });
    p.setDefaultTimeout(60000);
    const go = async (path) => {
      await p.goto(base + path);
      await p.waitForLoadState("networkidle");
    };
    const field = (name) => p.locator('[name="' + name + '"]');
    const click = (name) =>
      p.getByRole("button", { name, exact: true }).first().click();
    const visible = (text) =>
      p.getByText(text, { exact: true }).first().waitFor();
    const login = async (email, password = pwd) => {
      await go("/login");
      await field("email").fill(email);
      await field("password").fill(password);
      await field("password").press("Enter");
      await p.waitForURL("**/dashboard");
    };
    const check = async (name) => {
      assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        "overflow " + name,
      );
      if (process.env.SMOKE_IMAGES)
        await p.screenshot({
          path: process.env.SMOKE_IMAGES + "/" + name + ".png",
          fullPage: true,
        });
    };
    const logout = async () => {
      await p.locator("summary").click();
      await click("Sign out");
      await p.waitForURL("**/login");
    };
    const link = async (email, page) => {
      for (const file of fs.readdirSync(outbox)) {
        const m = JSON.parse(fs.readFileSync(outbox + "/" + file));
        if (m.to[0] === email && m.text.includes("/" + page + "#")) {
          await go("/" + page + "#" + m.text.split("#")[1].split(/\s/)[0]);
          return;
        }
      }
      throw Error("Missing development email");
    };
    const newPassword = async (pass) => {
      await field("password").fill(pass);
      await field("confirm").fill(pass);
    };
    const invite = async (email, role) => {
      await click("Manage users");
      await field("email").fill(email);
      await field("role").selectOption(role);
      await click("Invite user");
      await p.getByText(email, { exact: false }).first().waitFor();
    };
    await go("/login?next=https://invalid.example");
    await check("login-light");
    await click("dark theme");
    await p.setViewportSize(phone);
    await check("login-dark");
    await p.setViewportSize(desktop);
    await login("firstgear.admin@example.com");
    await invite(instructor, "instructor");
    await logout();
    console.log("Admin login, invitation and sign out passed");
    await link(instructor, "invite");
    await visible("instructor");
    await visible(instructor);
    await field("name").fill("Local Instructor");
    await newPassword(pwd);
    await click("Accept invitation");
    await p.waitForURL("**/login");
    await login(instructor);
    await visible("School access");
    await logout();
    console.log("Instructor activation passed");
    await p.setViewportSize(phone);
    await go("/register");
    await check("register");
    await field("school").fill("firstgear");
    await field("name").fill("Local Student");
    await field("email").fill(student);
    await newPassword(pwd);
    await click("Create account");
    await p.waitForURL("**/pending");
    await p.getByText(/Resend in/).waitFor();
    await link(student, "verify-email");
    await click("Verify email");
    await p.waitForURL("**/login");
    await login(student);
    await visible("School access");
    await check("mobile-dashboard");
    await p.locator("summary").click();
    await click("light theme");
    await p.waitForFunction(
      () => document.documentElement.dataset.theme === "light",
    );
    console.log("Registration, verification and mobile shell passed");
    const prior = await p.context().storageState();
    await go("/forgot-password");
    await field("email").fill(student);
    await click("Request reset link");
    await visible("Check your inbox");
    await link(student, "reset-password");
    await newPassword(pwd + "2");
    await click("Save password");
    await p.waitForURL("**/login");
    const old = await b.newContext({ storageState: prior });
    assert.equal(
      (await old.request.get("http://localhost:8000/api/v1/auth/me")).status(),
      401,
    );
    await old.close();
    await click("dark theme");
    await login(student, pwd + "2");
    await visible("School access");
    assert.equal(await p.locator("html").getAttribute("data-theme"), "light");
    await logout();
    console.log(
      "Reset, session invalidation and preference restoration passed",
    );
    await go("/reset-password#invalid");
    await visible("Request a replacement link");
    assert(!p.url().includes("#"));
    await p.setViewportSize({ width: 768, height: 1024 });
    await go("/login");
    await check("tablet");
    await login("hilltop.owner@example.com");
    await invite(student, "student");
    const sid = (
      await (await p.request.get("http://localhost:8000/api/v1/auth/me")).json()
    ).schools[0].id;
    await logout();
    await login(student, pwd + "2");
    await visible("School access");
    const unauthorized = await p.evaluate(async (id) => {
      const url = "http://localhost:8000/api/v1/";
      return [
        (
          await fetch(url + "auth/preferences", {
            method: "PATCH",
            credentials: "include",
            headers: { "Content-Type": "application/json", "X-CSRF": "1" },
            body: JSON.stringify({ school_id: id }),
          })
        ).status,
        (
          await fetch(url + "schools/" + id + "/members", {
            credentials: "include",
          })
        ).status,
      ];
    }, sid);
    assert.deepEqual(unauthorized, [403, 403]);
    await link(student, "invite");
    await click("Accept invitation");
    await visible("Choose a school");
    await check("school-picker");
    await p.getByRole("button", { name: /Hilltop Driving School/ }).click();
    await visible("School access");
    assert.equal(
      await p.getByLabel("School", { exact: true }).inputValue(),
      sid,
    );
    await logout();
    await login(student, pwd + "2");
    await visible("School access");
    assert.equal(
      await p.getByLabel("School", { exact: true }).inputValue(),
      sid,
    );
    console.log(
      "Invalid link, isolation, existing user, school selection and restoration passed",
    );
  } finally {
    await b.close();
  }
}
run().catch((error) => {
  console.error(error.message.split("#")[0]);
  process.exitCode = 1;
});
