const {chromium} = require(process.env.CHATTI_PLAYWRIGHT_PATH || 'playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try {
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  await page.goto('http://127.0.0.1:5059/login'); await page.locator('#email').fill('ray@example.test'); await page.locator('#password').fill('Test123!');
  await Promise.all([page.waitForURL('**/friends'),page.locator('.login-form button[type=submit]').click()]);
  await page.goto('http://127.0.0.1:5059/chat/2');
  await page.waitForFunction(()=>socket.connected);
  await page.locator('#inbox-search').fill('no-such-conversation');
  assert.equal(await page.locator('.chat-user:visible').count(),0);
  await page.locator('#inbox-search').fill('Michael');
  assert.equal(await page.locator('.chat-user:visible').count(),1);
  await page.locator('#chat-theme-toggle').click();
  assert.equal(await page.locator('#chat-settings-panel').isVisible(),true);
  await page.locator('#chat-settings-close').click();
  console.log('PASS: inbox filtering and relocated chat settings work');
  const before=await page.evaluate(()=>viewingState.enabled);
  await page.evaluate(()=>renderViewingSetting({...viewingState,enabled:!viewingState.enabled,version:viewingState.version-1}));
  assert.equal(await page.evaluate(()=>viewingState.enabled),before);
  console.log('PASS: stale frontend setting snapshots cannot override current state');
  await page.screenshot({path:'instance/receipt-browser-qa/chat-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await page.waitForTimeout(500);
  await page.locator('#chat-box').evaluate(el=>el.scrollTop=el.scrollHeight);
  const dimensions=await page.locator('.viewing-panel').evaluate(el=>({height:el.clientHeight,content:el.scrollHeight,width:document.documentElement.scrollWidth,viewport:innerWidth}));
  assert.ok(dimensions.content<=dimensions.height+1,JSON.stringify(dimensions));
  assert.ok(dimensions.width<=dimensions.viewport,JSON.stringify(dimensions));
  await page.screenshot({path:'instance/receipt-browser-qa/chat-mobile.png',fullPage:true});
  console.log('PASS: mobile privacy controls fit without clipping or horizontal page overflow');
  await page.evaluate(()=>{document.body.classList.remove('dark-mode');document.documentElement.classList.remove('dark-mode');document.querySelector('[data-theme="forest"]').click();});
  await page.waitForTimeout(500);
  await page.screenshot({path:'instance/receipt-browser-qa/chat-mobile-light.png',fullPage:true});
 } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1)});
