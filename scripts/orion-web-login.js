'use strict';
// Local read-only web-login staging worker. It never submits a form,
// refreshes the session, saves credentials, or transfers credits.
const http = require('node:http');
const assert = require('node:assert/strict');
const ORIGIN = 'https://orionstars.vip:8781';
const PORT = 8766;

function classify({ open, trusted, dashboard, login }) {
  if (!open) return 'browser_closed';
  if (!trusted) return 'unexpected_page';
  if (login) return 'login_required';
  if (dashboard) return 'dashboard_visible';
  return 'not_verified';
}

if (process.argv.includes('--self-test')) {
  assert.equal(classify({ open:true, trusted:true, login:true, dashboard:true }), 'login_required');
  assert.equal(classify({ open:true, trusted:true, dashboard:true }), 'dashboard_visible');
  assert.equal(classify({ open:true, trusted:false, dashboard:true }), 'unexpected_page');
  assert.equal(classify({ open:false }), 'browser_closed');
  assert.equal(classify({ open:true, trusted:true }), 'not_verified');
  console.log('5 status tests passed.');
  process.exit(0);
}

async function main() {
  const { chromium } = require('playwright');
  const browser = await chromium.launch({ headless: false });
  const page = await browser.newPage();
  let state = 'starting';
  let checkedAt = null;
  const setState = next => {
    checkedAt = new Date().toISOString();
    if (next !== state) {
      state = next;
      console.log('Web login status: ' + state);
      if (state === 'dashboard_visible') console.log('Dashboard visible. Web login test successful.');
      if (state === 'login_required') console.log('Please log in manually in the browser.');
    }
  };
  const server = http.createServer((req, res) => {
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('Content-Type', 'application/json');
    if (req.method !== 'GET' || req.url !== '/status') {
      res.writeHead(404); res.end(JSON.stringify({ error: 'Not found' })); return;
    }
    res.end(JSON.stringify({
      mode:'read_only_staging', state, checkedAt,
      serverSessionVerified:false, liveTransfersEnabled:false
    }));
  });
  let stopping = false;
  const stop = async () => {
    if (stopping) return;
    stopping = true;
    server.close();
    await browser.close().catch(() => {});
  };
  process.once('SIGINT', () => { void stop(); });
  try {
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(PORT, '127.0.0.1', resolve);
    });
    await page.goto(ORIGIN + '/default.aspx', { timeout: 60000 });
    console.log('Log in manually. Do not enter your password in Command Prompt.');
    console.log('Local status endpoint: http://127.0.0.1:' + PORT + '/status');
    while (!stopping && !page.isClosed()) {
      try {
        const trusted = new URL(page.url()).origin === ORIGIN;
        const login = trusted && await page.getByRole('textbox', {name:'Enter your username'}).first().isVisible().catch(() => false);
        const dashboard = trusted && await page.frameLocator('#frm_left_frm').getByText('User Management', {exact:true}).first().isVisible().catch(() => false);
        setState(classify({open:true, trusted, login, dashboard}));
      } catch {
        setState('not_verified');
      }
      await new Promise(resolve => setTimeout(resolve, 3000));
    }
  } finally {
    await stop();
  }
}

main().catch(() => {
  console.error('Web login could not start. Check Playwright installation and local port 8766.');
  process.exitCode = 1;
});
