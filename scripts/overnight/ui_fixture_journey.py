# Fixture-backed browser journey (desktop + mobile). Requires ui_fixture_api.py on 127.0.0.1:8000 and
# `next dev` with BRI_UI_AUTH_MODE=synthetic on 127.0.0.1:3110. Not authenticated acceptance.
import json, sys
from playwright.sync_api import sync_playwright
B='http://127.0.0.1:3110'; import os; out=os.environ.get('BRI_SHOTS','./shots/'); os.makedirs(out, exist_ok=True)
log=[]
with sync_playwright() as p:
    b=p.chromium.launch()
    for name,vp in [('desktop',{'width':1360,'height':900}),('mobile',{'width':390,'height':844})]:
        pg=b.new_page(viewport=vp); errors=[]
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.on('console', lambda m: errors.append(m.text) if m.type=='error' else None)
        pg.goto(B+'/knowledge'); pg.wait_for_selector('text=Available approved records', timeout=30000)
        pg.screenshot(path=out+f'{name}-knowledge.png', full_page=True)
        pg.fill('#protected-knowledge-query','duplicate reference receipt'); pg.click('button:has-text("Search")')
        pg.wait_for_selector('.search-results .status-pill', timeout=30000)
        status=pg.inner_text('.search-results .status-pill')
        pg.screenshot(path=out+f'{name}-search.png', full_page=True)
        pg.fill('#protected-knowledge-query','swimming pool helicopter'); pg.click('button:has-text("Search")')
        pg.wait_for_selector('text=Insufficient evidence', timeout=30000)
        pg.screenshot(path=out+f'{name}-search-empty.png', full_page=False)
        pg.click('.knowledge-list-panel .knowledge-title >> nth=0'); pg.wait_for_selector('.evidence-trail', timeout=30000)
        pg.screenshot(path=out+f'{name}-record.png', full_page=True)
        pg.click('text=Inspect source provenance'); pg.wait_for_selector('text=SOURCE OBJECT', timeout=30000)
        pg.screenshot(path=out+f'{name}-source.png', full_page=True)
        pg.goto(B+'/intelligence'); pg.wait_for_selector('#intelligence-question', timeout=30000)
        pg.select_option('select >> nth=1', label='Dienstverleningsbeleid')
        pg.fill('#intelligence-question','duplicate reference receipt channel')
        pg.click('button:has-text("Compose evidence brief")')
        pg.wait_for_selector('.brief, .state-error', timeout=30000)
        pg.screenshot(path=out+f'{name}-brief.png', full_page=True)
        brief=pg.inner_text('.brief-summary') if pg.query_selector('.brief-summary') else pg.inner_text('.state-error')
        with pg.expect_download() as dl: pg.click('text=Revalidate and export report (Markdown)')
        md=open(dl.value.path()).read()
        log.append({'viewport':name,'search_status':status,'brief':brief[:300],'markdown_has_summary':'Summary of captured evidence' in md,'console_errors':errors[:5]})
        pg.close()
    b.close()
print(json.dumps(log,indent=1))
