const {chromium}=require(process.env.CHATTI_PLAYWRIGHT_PATH || 'playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:5059/login');await page.locator('#email').fill('ray@example.test');await page.locator('#password').fill('Test123!');await Promise.all([page.waitForURL('**/friends'),page.locator('.login-form button[type=submit]').click()]);
 for(const mode of ['light','dark']){
  await page.goto('http://127.0.0.1:5059/settings');
  const form=page.locator('form').filter({has:page.locator('input[name=section][value=appearance]')});
  await form.locator(`input[name=appearance_mode][value=${mode}]`).check();
  await Promise.all([page.waitForURL('**/settings'),form.locator('button[type=submit]').click()]);
  await page.waitForFunction(mode=>document.body.dataset.appearanceMode===mode,mode);
  for(const route of ['/','/friends','/people','/explore','/status','/profile','/settings']){
   const response=await page.goto('http://127.0.0.1:5059'+route);assert.equal(response.status(),200,route);
   await page.setViewportSize({width:1440,height:1000});await page.waitForTimeout(350);
   assert.equal(await page.locator('.navbar .nav-links a.active').count(),1,route);
   await page.setViewportSize({width:390,height:844});await page.waitForTimeout(350);
   const width=await page.evaluate(()=>({page:document.documentElement.scrollWidth,viewport:innerWidth}));
   assert.ok(width.page<=width.viewport+1,`${mode} ${route} overflows: ${JSON.stringify(width)}`);
   if(['/friends','/settings','/profile'].includes(route))await page.screenshot({path:`instance/receipt-browser-qa/${route.slice(1)}-${mode}-mobile.png`,fullPage:true});
  }
  console.log(`PASS: all seven main pages render in ${mode} mode, show the active navigation section, and fit mobile width`);
 }
 assert.deepEqual(errors,[]);console.log('App smoke browser errors:',JSON.stringify(errors));
 await page.goto('http://127.0.0.1:5059/logout');assert.ok(page.url().includes('logged-out') || await page.locator('.login-form').count() || await page.locator('a[href="/login"]').count());
 console.log('PASS: Logout remains accessible');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
