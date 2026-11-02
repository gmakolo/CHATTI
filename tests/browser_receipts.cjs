const {chromium}=require(process.env.CHATTI_PLAYWRIGHT_PATH || 'playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try {
  const ca=await browser.newContext({viewport:{width:1440,height:1000}}),cb=await browser.newContext({viewport:{width:1440,height:1000}});
  const a=await ca.newPage(),b=await cb.newPage(),errors=[];
  [a,b].forEach(page=>page.on('pageerror',e=>errors.push(e.message)));
  const nonce=Date.now(),receiptText='Browser receipt verification '+nonce,immediateText='View then expire in browser '+nonce;
  const text24='24 hour message '+nonce,text30='30 day message '+nonce,normal='Ordinary messages stay '+nonce;
  async function login(p,email){await p.goto('http://127.0.0.1:5059/login');await p.locator('#email').fill(email);await p.locator('#password').fill('Test123!');await Promise.all([p.waitForURL('**/friends'),p.locator('.login-form button[type=submit]').click()]);}
  await login(a,'ray@example.test');await login(b,'michael@example.test');
  await a.goto('http://127.0.0.1:5059/chat/2');await b.goto('http://127.0.0.1:5059/chat/1');
  for(const p of [a,b])await p.waitForFunction(()=>socket.connected);
  // Isolated headless contexts both report focused; emulate focus explicitly.
  async function focusB(value){await b.evaluate(focused=>{window.__qaFocused=focused;Object.defineProperty(document,'hasFocus',{configurable:true,value:()=>window.__qaFocused});window.dispatchEvent(new Event(focused?'focus':'blur'));},value);}
  async function setMode(page,mode){if(await page.locator('#viewing-panel').isHidden())await page.locator('#viewing-toggle').click();await page.locator('#viewing-mode').selectOption(mode);await page.locator('#viewing-save').click();for(const p of [a,b])await p.waitForFunction(mode=>viewingState.mode===mode,mode);}
  async function send(page,text){await page.locator('#messageInput').fill(text);await page.locator('#sendBtn').click();}
  await setMode(a,'off');await focusB(false);await send(a,receiptText);
  const receipt=a.locator('.bubble').filter({hasText:receiptText});await receipt.locator('.message-receipt.delivered').waitFor();
  await a.waitForTimeout(1200);assert.equal(await receipt.locator('.message-receipt.seen').count(),0);
  await focusB(true);await receipt.locator('.message-receipt.seen').waitFor();
  await b.locator('.bubble').filter({hasText:receiptText}).locator('.message-receipt.seen').waitFor();
  await a.reload();await receipt.locator('.message-receipt.seen').waitFor();
  console.log('PASS: delivered stays unread while unfocused; viewed receipts reach both users and survive refresh');
  await setMode(a,'seen');await b.getByText(/Ray changed the disappearing-message timer to Delete Immediately After Viewing/).last().waitFor();
  await b.locator('#viewing-keep').click();await a.getByText(/Michael kept Delete Immediately After Viewing/).last().waitFor();
  await focusB(false);await send(a,immediateText);await b.getByText(immediateText,{exact:true}).waitFor();
  await a.waitForTimeout(1600);assert.equal(await a.getByText(immediateText,{exact:true}).count(),1);
  await b.evaluate(()=>socket.disconnect());
  await focusB(true);await b.waitForTimeout(1000);await b.evaluate(()=>socket.connect());
  for(const p of [a,b])await p.getByText(immediateText,{exact:true}).waitFor({state:'detached',timeout:5000});
  console.log('PASS: immediate mode notifies both users, supports Keep enabled, and removes after recipient viewing even following a disconnected acknowledgement');
  await setMode(b,'24h');await send(a,text24);
  await b.locator('.bubble').filter({hasText:text24}).locator('.message-receipt.seen').waitFor();
  await a.locator('#chat-photo-file').setInputFiles({name:'timer.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aD1sAAAAASUVORK5CYII=','base64')});
  await b.locator('.chat-shared-photo').last().waitFor();
  const media=await b.locator('.chat-shared-photo').last().getAttribute('src');
  await a.reload();await b.reload();await b.getByText(text24,{exact:true}).waitFor();
  for(const p of [a,b])await p.waitForFunction(()=>viewingState.mode==='24h');
  console.log('PASS: 24-hour setting and viewed content survive refresh before their deadline');
  let advance=await a.request.post('http://127.0.0.1:5059/__qa__/advance-time',{data:{seconds:86401}});assert.equal(advance.ok(),true);
  for(const p of [a,b])await p.getByText(text24,{exact:true}).waitFor({state:'detached',timeout:7000});
  assert.equal((await a.request.get('http://127.0.0.1:5059'+media)).status(),404);
  console.log('PASS: accelerated 24-hour expiration removes text/photo from both chats and denies direct media access');
  await setMode(b,'30d');await send(a,text30);await b.getByText(text30,{exact:true}).waitFor();
  advance=await a.request.post('http://127.0.0.1:5059/__qa__/advance-time',{data:{seconds:30*86400+2}});assert.equal(advance.ok(),true);
  for(const p of [a,b])await p.getByText(text30,{exact:true}).waitFor({state:'detached',timeout:7000});
  await setMode(a,'off');await send(a,normal);await b.locator('.bubble').filter({hasText:normal}).locator('.message-receipt.seen').waitFor();
  for(const p of [a,b]){await p.reload();await p.waitForFunction(()=>viewingState.mode==='off');assert.equal(await p.getByText(normal,{exact:true}).count(),1);assert.equal(await p.getByText(text24,{exact:true}).count(),0);assert.equal(await p.getByText(text30,{exact:true}).count(),0);}
  console.log('PASS: accelerated 30-day expiration reaches both users; Off preserves unexpired messages without restoring expired history');
  assert.deepEqual(errors,[]);console.log('Browser errors:',JSON.stringify(errors));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
