const {chromium}=require(process.env.CHATTI_PLAYWRIGHT_PATH || 'playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try {
  const page=await browser.newPage({viewport:{width:1280,height:1000}}); const errors=[]; page.on('pageerror',e=>errors.push(e.message));
  const nonce=Date.now(); const username='Signup'+nonce, email=`signup${nonce}@example.test`, password='A flexible passphrase with symbols!';
  await page.goto('http://127.0.0.1:5059/signup');
  const user=page.locator('#signup-username'), mail=page.locator('#signup-email'), pass=page.locator('#signup-password'), submit=page.locator('#signup-submit');
  const send=async()=>{await submit.click(); await page.waitForFunction(()=>document.querySelector('#signup-submit') && !document.querySelector('#signup-submit').disabled);};
  async function preserved(u=username,e=email,p=null){assert.equal(await user.inputValue(),u);assert.equal(await mail.inputValue(),e);if(p!==null)assert.equal(await pass.inputValue(),p);}
  await user.fill(username); await mail.fill(email); await pass.fill('short'); await send();
  assert.match(await page.locator('#password-error').innerText(),/at least 8/); await preserved(username,email,'short');
  console.log('PASS: short password shows inline error and keeps all entries');
  await pass.fill('x'.repeat(129)); await send();
  assert.match(await page.locator('#password-error').innerText(),/128/); await preserved(username,email,'x'.repeat(129));
  console.log('PASS: long password is rejected without truncation or identity loss');
  await page.screenshot({path:'instance/receipt-browser-qa/signup-errors.png',fullPage:true});
  await pass.fill(password); await mail.fill('bad-email'); await send();
  assert.match(await page.locator('#email-error').innerText(),/valid email/); await preserved(username,'bad-email',password);
  console.log('PASS: invalid email is reported separately and preserves the password');
  await mail.fill(email); await user.fill('Ray'); await send();
  assert.match(await page.locator('#username-error').innerText(),/taken/); await preserved('Ray',email,password);
  console.log('PASS: backend username rejection preserves all entries');
  await user.fill(username); await mail.fill('ray@example.test'); await send();
  assert.match(await page.locator('#email-error').innerText(),/already uses/); await preserved(username,'ray@example.test',password);
  console.log('PASS: backend email rejection preserves all entries');
  await page.locator('[data-password-toggle]').check(); assert.equal(await pass.getAttribute('type'),'text');
  await page.locator('[data-password-toggle]').uncheck(); assert.equal(await pass.getAttribute('type'),'password');
  console.log('PASS: visibility toggle preserves password contents');
  await mail.fill(email);
  await Promise.all([page.waitForURL('**/login'),submit.click()]);
  await page.locator('#email').fill(email);await page.locator('#password').fill(password);
  await Promise.all([page.waitForURL('**/friends'),page.locator('.login-form button[type=submit]').click()]);
  console.log('PASS: corrected signup succeeds without starting over; long-password login succeeds');
  assert.deepEqual(errors,[]);console.log('Browser errors:',JSON.stringify(errors));
  const mobile=await browser.newPage({viewport:{width:390,height:844}}); await mobile.goto('http://127.0.0.1:5059/signup');
  assert.ok(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await mobile.screenshot({path:'instance/receipt-browser-qa/signup-mobile.png',fullPage:true});
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
