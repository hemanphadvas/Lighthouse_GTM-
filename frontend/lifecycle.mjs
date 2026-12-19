import { chromium } from 'playwright-core';
import { randomUUID } from 'node:crypto';

const browser = await chromium.launch({channel: 'chrome'});
try {
  const page = await browser.newPage({baseURL: 'http://127.0.0.1:8000'});
  page.setDefaultTimeout(10000);
  page.on('pageerror', console.error);
  const email = randomUUID() + '@example.org';
  const password = randomUUID();
  async function submit(secret, label) {
    await page.locator('#email').fill(email);
    await page.locator('#password').fill(secret);
    await page.getByRole('button', {name: label, exact: true}).click();
  }
  async function logout() {
    await page.getByText(email).waitFor();
    await page.getByRole('button', {name: 'Sign out'}).click();
    await page.waitForURL('**/login/');
  }
  await page.goto('/signup/');
  await submit(password, 'Create account');
  await logout();
  await submit('incorrect', 'Sign in');
  await page.getByText('Incorrect email or password.').waitFor();
  await submit(password, 'Sign in');
  await page.getByText(email).waitFor();
  await page.reload();
  await logout();
  const redirected = await page.evaluate(async () => (await fetch('/app/', {redirect:'manual'})).type);
  if (redirected !== 'opaqueredirect') throw Error('Protected page was accessible');
  console.log('Browser authentication lifecycle passed');
} finally {
  await browser.close();
}
