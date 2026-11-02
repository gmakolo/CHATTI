const {chromium}=require(process.env.CHATTI_PLAYWRIGHT_PATH || 'playwright');
const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,channel:'msedge'});try{
const p=await browser.newPage();const errors=[];p.on('pageerror',e=>errors.push(e.message));
await p.goto('http://127.0.0.1:5059/login');await p.locator('#email').fill('ray@example.test');await p.locator('#password').fill('Test123!');await Promise.all([p.waitForURL('**/friends'),p.locator('.login-form button[type=submit]').click()]);await p.goto('http://127.0.0.1:5059/chat/2');await p.waitForFunction(()=>socket.connected);
await p.locator('#viewing-mode').selectOption('30d');await p.locator('#viewing-save').click();await p.locator('#viewing-panel').waitFor({state:'hidden'});
assert.equal(await p.locator('#viewing-toggle').getAttribute('aria-expanded'),'false');console.log('PASS: successful Save closes Conversation Privacy panel');
await p.locator('#viewing-toggle').click();await p.locator('#viewing-panel').waitFor({state:'visible'});assert.equal(await p.locator('#viewing-mode').inputValue(),'30d');console.log('PASS: Privacy button reopens panel with saved timer');
await p.route('**/chat/2/viewing',async route=>{if(route.request().method()==='POST')await route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({ok:false,error:'Timer changed. Try again.'})});else await route.continue();});
await p.locator('#viewing-save').click();await p.waitForFunction(()=>!document.querySelector('#viewing-save').disabled);assert.equal(await p.locator('#viewing-panel').isVisible(),true);console.log('PASS: unsuccessful Save keeps panel open');
assert.deepEqual(errors,[]);console.log('Browser errors:',JSON.stringify(errors));
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1)});
