'use strict';
// Read-only notification pilot. No CAPTCHA forwarding, solving, login
// automation, session persistence, or game account/credit changes.
const assert = require('node:assert/strict');
const ORIGIN = 'https://orionstars.vip:8781';

const messages = {
  login_required: 'Orion Stars: Login required. Automation is paused. Complete verification manually in the authorized browser.',
  dashboard_visible: 'Orion Stars: Dashboard visible. Login appears complete. Live transfers remain disabled in this test.',
  unavailable: 'Orion Stars: Dashboard unavailable or unverified. Keep automation paused.'
};

function notifier(send) {
  let last = null;
  return async state => {
    if (state === last) return;
    // A send failure stays unacknowledged; caller can retry later.
    await send(messages[state]);
    last = state;
  };
}

function classify(login, dashboard) {
  if (login) return 'login_required';
  if (dashboard) return 'dashboard_visible';
  return 'unavailable';
}

async function selfTest() {
  const sent = [];
  const notify = notifier(async msg => { sent.push(msg); });
  await notify('login_required');
  await notify('login_required');
  assert.equal(sent.length, 1);
  await notify('dashboard_visible');
  await notify('unavailable');
  assert.equal(sent.length, 3);
  assert.equal(classify(true, true), 'login_required');
  assert.equal(classify(false, false), 'unavailable');
  let fail = true, attempts = 0;
  const retry = notifier(async () => { attempts++; if (fail) throw Error('simulated'); });
  await assert.rejects(() => retry('login_required'));
  fail = false;
  await retry('login_required');
  await retry('login_required');
  assert.equal(attempts, 2);
  console.log('Alert logic tests passed. No Telegram messages sent.');
}

async function sendTelegram(text) {
  const token = process.env.ORION_TELEGRAM_BOT_TOKEN;
  const chat = process.env.ORION_TELEGRAM_CHAT_ID;
  if (!token || !chat) {
    console.log('[DEMO ALERT] ' + text);
    return;
  }
  if (!/^\d+:[A-Za-z0-9_-]+$/.test(token) || !/^-?\d+$/.test(chat)) {
    throw new Error('Check local Telegram configuration.');
  }
  const res = await fetch('https://api.telegram.org/bot' + token + '/sendMessage', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({chat_id:chat, text, protect_content:true}),
    signal: AbortSignal.timeout(10000)
  });
  const result = await res.json();
  if (!res.ok || result.ok !== true) throw new Error('Telegram delivery failed.');
  console.log('Telegram alert accepted.');
}

async function main() {
  if (process.argv.includes('--self-test')) return selfTest();
  if (process.argv.includes('--test-alert')) {
    return sendTelegram('ElizaGaming: Orion Stars notification test. No action needed.');
  }
  const { chromium } = require('playwright');
  const browser = await chromium.launch({headless:false});
  const page = await browser.newPage();
  const notify = notifier(sendTelegram);
  let failUntil = 0, lastCandidate = null, count = 0;
  try {
    await page.goto(ORIGIN + '/default.aspx');
    while (!page.isClosed()) {
      let state = 'unavailable';
      try {
        if (new URL(page.url()).origin === ORIGIN) {
          const login = await page.getByRole('textbox', {name:'Enter your username'}).first().isVisible().catch(() => false);
          const dashboard = await page.frameLocator('#frm_left_frm').getByText('User Management', {exact:true}).first().isVisible().catch(() => false);
          state = classify(login, dashboard);
        }
      } catch { /* Unverified is always paused. */ }
      count = state === lastCandidate ? count + 1 : 1;
      lastCandidate = state;
      if (count >= 2 && Date.now() >= failUntil) {
        try { await notify(state); }
        catch { console.log('Alert delivery failed; will retry in 30 seconds.'); failUntil = Date.now() + 30000; }
      }
      await new Promise(r => setTimeout(r, 3000));
    }
  } finally { await browser.close().catch(() => {}); }
}
main().catch(() => { console.error('Notification pilot stopped. Verify local setup.'); process.exitCode=1; });
