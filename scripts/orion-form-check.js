'use strict';
// Local staging diagnostic: no credentials recorded, no transfers submitted.
const { chromium } = require('playwright');
const readline = require('node:readline/promises');
const { stdin, stdout } = require('node:process');

const TEST_ACCOUNT = process.env.ORION_TEST_ACCOUNT;
if (!TEST_ACCOUNT) {
  console.error('Set ORION_TEST_ACCOUNT to your authorized staging account before running this diagnostic.');
  process.exit(1);
}
const URL = 'https://orionstars.vip:8781/default.aspx';

async function inspectForm(page, action) {
  const dialog = page.frameLocator('#Container iframe');
  const fields = dialog.locator('input:not([type="hidden"]), textarea, select');
  await fields.first().waitFor({ timeout: 15000 });
  // Verify the dedicated test account without returning any field values.
  const matches = await fields.evaluateAll((nodes, account) =>
    nodes.some(node => node.value === account), TEST_ACCOUNT);
  if (!matches) {
    throw new Error('Wrong account or form not ready; no details collected.');
  }
  const controls = await fields.evaluateAll(nodes =>
    nodes.map(node => ({
      tag: node.tagName.toLowerCase(),
      id: node.id || null,
      name: node.name || null,
      type: node.type || null,
      readOnly: Boolean(node.readOnly),
      disabled: Boolean(node.disabled)
    }))
  );
  return { action, controls };
}

async function run() {
  const rl = readline.createInterface({ input: stdin, output: stdout });
  const browser = await chromium.launch({ headless: false });
  try {
    const page = await browser.newPage();
    await page.goto(URL);
    console.log('Log in manually. Never enter credentials in Command Prompt.');
    console.log('Use only the authorized test account: ' + TEST_ACCOUNT);
    await rl.question('In Orion Stars, select the test account, open Recharge, leave all fields unchanged, then press Enter here: ');
    const recharge = await inspectForm(page, 'recharge');
    await rl.question('Close Recharge using X, open Redeem for the same test account, leave all fields unchanged, then press Enter here: ');
    const redeem = await inspectForm(page, 'redeem');
    console.log('\nFORM CHECK COMPLETE (no field values or passwords included):');
    console.log(JSON.stringify({ recharge, redeem }, null, 2));
    console.log('No submit buttons were clicked. No credits were transferred.');
    await rl.question('Copy the result above, then press Enter to close the browser: ');
  } catch (error) {
    console.error('Form check stopped. Confirm that the requested form is open for the test account. No submission was attempted.');
    process.exitCode = 1;
  } finally {
    rl.close();
    await browser.close();
  }
}

run().catch(() => {
  console.error('Could not start browser. Confirm that Playwright and Chromium are installed.');
  process.exitCode = 1;
});
