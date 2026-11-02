const {chromium}=require(process.env.CHATTI_PLAYWRIGHT_PATH || 'playwright');
const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,channel:'msedge'});try{
const a=await (await browser.newContext()).newPage(),b=await(await browser.newContext()).newPage(),errors=[];
for(const p of [a,b])p.on('pageerror',e=>errors.push(e.message));
async function login(p,email,peer){await p.goto('http://127.0.0.1:5059/login');await p.locator('#email').fill(email);await p.locator('#password').fill('Test123!');await Promise.all([p.waitForURL('**/friends'),p.locator('.login-form button[type=submit]').click()]);await p.goto('http://127.0.0.1:5059/chat/'+peer);await p.waitForFunction(()=>socket.connected);}
await login(a,'ray@example.test',2);await login(b,'michael@example.test',1);
async function mode(value){if(await a.locator('#viewing-panel').isHidden())await a.locator('#viewing-toggle').click();await a.locator('#viewing-mode').selectOption(value);await a.locator('#viewing-save').click();for(const p of[a,b])await p.waitForFunction(m=>viewingState.mode===m,value);await a.waitForFunction(()=>!document.querySelector('#viewing-save').disabled);}
async function send(text){await a.locator('#messageInput').fill(text);await a.locator('#sendBtn').click();await b.getByText(text,{exact:true}).waitFor();}
async function gone(text){for(const p of[a,b])await p.getByText(text,{exact:true}).waitFor({state:'detached',timeout:5000});}
const id=Date.now(),read='Existing viewed '+id,unread='Existing unread '+id,day='Existing day old '+id,month='Existing month old '+id;
await mode('off');await send(read);await a.locator('.bubble').filter({hasText:read}).locator('.message-receipt.seen').waitFor();
await b.evaluate(()=>{window.__focus=false;Object.defineProperty(document,'hasFocus',{configurable:true,value:()=>window.__focus});});
await send(unread);await mode('seen');await gone(read);assert.equal(await b.getByText(unread,{exact:true}).count(),1);
console.log('PASS: Save removes existing viewed messages from both chats while preserving existing unread messages');
await b.evaluate(()=>{window.__focus=true;window.dispatchEvent(new Event('focus'));});await gone(unread);
console.log('PASS: existing unread message disappears after recipient viewing');
await mode('off');await send(day);await a.request.post('http://127.0.0.1:5059/__qa__/advance-time',{data:{seconds:86401}});await mode('24h');await gone(day);
console.log('PASS: Save 24 Hours immediately expires older existing messages using original sending time');
await mode('off');await send(month);await a.request.post('http://127.0.0.1:5059/__qa__/advance-time',{data:{seconds:30*86400+1}});await mode('30d');await gone(month);
await mode('off');for(const p of[a,b]){await p.reload();assert.equal(await p.getByText(month,{exact:true}).count(),0);assert.ok(await p.locator('.chat-system-message').count()>0);}
console.log('PASS: Save 30 Days expires older history; Off and refresh do not restore expired content; system notices remain');
assert.deepEqual(errors,[]);console.log('Browser errors:',JSON.stringify(errors));
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1)});
