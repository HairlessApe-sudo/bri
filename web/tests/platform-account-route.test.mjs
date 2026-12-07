import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,existsSync} from 'node:fs';
const source=p=>readFileSync(new URL('../src/'+p,import.meta.url),'utf8');
test('account remains separate from customer routes under the persistent common authenticated shell',()=>{
 assert.ok(existsSync(new URL('../src/app/(authenticated)/(identity)/account/page.tsx',import.meta.url)));
 assert.match(source('app/(authenticated)/(identity)/layout.tsx'),/requireNavigationContext/);
 assert.match(source('app/(authenticated)/(workspace)/(customer)/layout.tsx'),/requireNavigationContext\('customer'\)/);
 assert.match(source('app/(authenticated)/layout.tsx'),/navigationContext=\{session.context\}/);
 assert.match(source('app/(authenticated)/platform-administration/page.tsx'),/requireNavigationContext\('platform'\)/);
});
test('workspace selection changes navigation only and persistent account/signout remain',()=>{
 const shell=source('components/app-shell.tsx');
 assert.match(shell,/workspace-selector/);assert.match(shell,/availableWorkspaces/);assert.match(shell,/My Account/);
 assert.match(shell,/router.push\(next.navigation/);assert.match(shell,/method: 'DELETE'/);
 assert.doesNotMatch(shell,/assign_role|grant_permission|platform_admin.*POST/);
});
