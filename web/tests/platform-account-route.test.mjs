import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';

const source=p=>readFileSync(new URL('../src/'+p,import.meta.url),'utf8');
test('account route has its own native admission gate without mounting a customer route',()=>{
 assert.ok(existsSync(new URL('../src/app/(identity)/account/page.tsx',import.meta.url)));
 const layout=source('app/(identity)/layout.tsx');
 assert.match(layout,/readWorkspaceAuth/);
 assert.match(layout,/readWorkspaceAdmission/);
 assert.match(layout,/workspace !== 'customer' && admission.workspace !== 'platform'/);
 assert.doesNotMatch(layout,/PlatformWorkspace|ProductPreview|Demo/);
 assert.ok(!existsSync(new URL('../src/app/(workspace)/account/page.tsx',import.meta.url)));
 const customer=source('app/(workspace)/layout.tsx');
 assert.match(customer,/PlatformWorkspace status=\{admission.noordlicht\}/);
});
test('platform navigation exposes only own account and overview, not customer authority',()=>{
 const shell=source('components/app-shell.tsx');
 assert.match(shell,/platform \? \[links\[0\], accountLink\]/);
 assert.match(shell,/const accountLink = \{ href: '\/account'/);
});
