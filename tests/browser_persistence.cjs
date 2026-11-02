const {chromium} = require(process.env.CHATTI_PLAYWRIGHT_PATH || 'playwright');
const assert = require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try {
  for(const [email,peer] of [['ray@example.test',2],['michael@example.test',1]]) {
   const context=await browser.newContext(); const page=await context.newPage();
   await page.goto('http://127.0.0.1:5059/login');
   await page.locator('#email').fill(email); await page.locator('#password').fill('Test123!');
   await Promise.all([page.waitForURL('**/friends'),page.locator('.login-form button[type=submit]').click()]);
   await page.goto(`http://127.0.0.1:5059/chat/${peer}`);
   await page.waitForFunction(mode=>viewingState.mode===mode,process.env.EXPECT_TIMER || 'off');
   const message=page.locator('.bubble').filter({hasText:'Ordinary messages stay'}).last();
   await message.locator('.message-receipt.seen').waitFor();
   assert.equal(await page.getByText(/View then expire in browser/).count(),0);
   assert.equal(await page.getByText(/^(24 hour message|30 day message) /).count(),0);
   await context.close();
  }
  console.log('PASS: fresh sign-ins for both accounts after server restart preserve settings and read receipts; expired messages stay absent');
 } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1)});
