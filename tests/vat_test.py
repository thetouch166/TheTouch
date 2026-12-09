# VAT shows only for a VAT-registered shop: with no VAT number (TRN) in Settings there is no VAT line on the website,
# checkout, invoice, POS, receipt or reports, and new orders carry vat 0; with a TRN it all comes back. Prices never change.
# Needs the local server: `npx wrangler pages dev --port 8788` (test database in .dev.vars).
# Run: python tests/vat_test.py <folder for screenshots>
import sys, json, urllib.request
from playwright.sync_api import sync_playwright
B, out = 'http://127.0.0.1:8788', sys.argv[1]
ok = True
def check(name, cond, extra=''):
    global ok; ok = ok and bool(cond); print(('PASS ' if cond else 'FAIL ') + name + (f'  [{extra}]' if extra != '' else ''))
def api(method, path, body=None, token=None):
    req = urllib.request.Request(B + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header('Content-Type', 'application/json')
    if token: req.add_header('Authorization', 'Bearer ' + token)
    try:
        with urllib.request.urlopen(req, timeout=40) as r: return r.status, json.loads(r.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read().decode() or '{}')
        except Exception: return e.code, {}
tok = api('POST', '/api/login', {'email': 'owner@thetouch.ae', 'pass': 'secret123'})[1]['token']
S0 = api('GET', '/api/db/settings/main', token=tok)[1]; trn0, rate0 = S0.get('trn', ''), S0.get('vatRate', 5); pay0 = S0.get('onlinePayments')
api('PATCH', '/api/db/settings/main', {'onlinePayments': ['cod', 'card_on_delivery', 'link']}, tok)   # this test places an order without a card payment; the shop itself is card only
made, stock = [], {}
with sync_playwright() as pw:
    b = pw.chromium.launch(); errs = []
    for trn in ('', '100000000000003'):
        on = bool(trn); tag = 'VAT on' if on else 'no VAT number'
        api('PATCH', '/api/db/settings/main', {'trn': trn, 'vatRate': 5}, tok)
        # website on a phone
        m = b.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True).new_page(); m.on('pageerror', lambda e: errs.append('web ' + str(e)[:160]))
        m.goto(B + '/'); m.wait_for_function("document.querySelector('#vatNote')&&typeof S!=='undefined'&&S", timeout=40000); m.wait_for_timeout(600)
        foot = m.inner_text('#vatNote')
        check(f'{tag}: footer says "{foot}"', ('VAT' in foot) == on and 'AED' in foot)
        m.goto(B + '/p/kunafah'); m.wait_for_selector('#add'); m.wait_for_timeout(500)
        pv = m.inner_text('.pdp .vat'); price0 = m.inner_text('#pp')
        check(f'{tag}: product page "{pv}" · price {price0}', ('VAT' in pv) == on and 'per kg' in price0)
        m.click('#add'); m.wait_for_timeout(600)
        cart = m.inner_text('#cart') if m.locator('#cart').count() else ''
        check(f'{tag}: bag note', ('VAT' in cart) == on, cart[-80:].replace('\n', ' '))
        m.goto(B + '/checkout'); m.wait_for_selector('#cof'); m.wait_for_timeout(800)
        st = m.inner_text('#sumTot')
        check(f'{tag}: checkout total', ('VAT' in st) == on, st.replace('\n', ' '))
        m.fill('input[name=name]', 'Rima Tester'); m.fill('input[name=phone]', '0501234567'); m.click('#mode button[data-m=pickup]')
        m.screenshot(path=f'{out}/vat-checkout-{int(on)}.png', full_page=True)
        m.click('#place'); m.wait_for_url('**/order/**', timeout=30000); m.wait_for_selector('#invc', timeout=20000); m.wait_for_timeout(1200)
        last = m.evaluate("JSON.parse(sessionStorage.tt_last)"); made.append(last['id'])
        inv = m.inner_text('#invc'); o = api('GET', '/api/db/orders/' + last['id'], token=tok)[1]
        check(f'{tag}: website invoice', ('VAT' in inv) == on and 'Rima Tester' in inv, inv.replace('\n', ' | ')[-160:])
        check(f'{tag}: saved order vat = {o.get("vat")} (total {o.get("total")})', (o.get('vat', 0) > 0) == on and o.get('total', 0) > 0)
        m.screenshot(path=f'{out}/vat-invoice-{int(on)}.png', full_page=True)
        m.goto(B + '/terms'); m.wait_for_timeout(1200)
        check(f'{tag}: terms page', ('5% VAT' in m.inner_text('main')) == on)
        m.evaluate("localStorage.removeItem('tt_cart')"); m.context.close()
        # admin: POS sale, receipt, reports
        a = b.new_context(viewport={'width': 1366, 'height': 820}).new_page(); a.on('pageerror', lambda e: errs.append('admin ' + str(e)[:160]))
        a.goto(B + '/admin.html'); a.wait_for_selector('input[type=email], #view', timeout=60000)
        if a.locator('input[type=email]').count():
            a.fill('input[type=email]', 'owner@thetouch.ae'); a.fill('input[type=password]', 'secret123'); a.keyboard.press('Enter')
        a.wait_for_function("typeof PRODUCTS!=='undefined'&&PRODUCTS.length>5&&typeof ORDERS!=='undefined'", timeout=60000); a.wait_for_timeout(1200)
        a.evaluate("document.querySelectorAll('#modalRoot [data-close]').forEach(b=>b.click())")
        if not a.evaluate("!!SHIFT"):
            a.evaluate("go('pos')"); a.wait_for_timeout(500); a.evaluate("openShiftModal()"); a.wait_for_timeout(500)
            a.locator('.modal input').first.fill('500'); a.locator('.modal .btn.b-dark, .modal .btn.b-ok').last.click(); a.wait_for_timeout(1500)
        a.evaluate("document.querySelectorAll('#modalRoot [data-close]').forEach(b=>b.click());go('pos');T.lines=[];T.fulfil='instore';saveT()"); a.wait_for_timeout(500)
        pid = a.evaluate("(()=>{const p=PRODUCTS.find(p=>p.unit==='kg'&&p.active!==false&&p.stock>1);return p.id})()")
        if pid not in stock: stock[pid] = a.evaluate(f"PRODUCTS.find(p=>p.id==='{pid}').stock")
        a.evaluate(f"addLine(PRODUCTS.find(p=>p.id==='{pid}'),1,250)"); a.wait_for_timeout(400)
        check(f'{tag}: POS bag total', ('VAT' in a.inner_text('#view')) == on)
        a.evaluate("payModal()"); a.wait_for_selector('.paytabs button[data-m=card]'); a.click('.paytabs button[data-m=card]'); a.wait_for_timeout(300); a.click('#pok'); a.wait_for_timeout(1600)
        po = a.evaluate("ORDERS.filter(o=>o.channel==='pos').sort((x,y)=>y.created-x.created)[0]"); made.append(po['id'])
        rc = a.evaluate("(o=>{const d=document.createElement('div');d.innerHTML=receiptHTML(o);return d.innerText})(ORDERS.find(o=>o.id===%s))" % json.dumps(po['id']))
        check(f'{tag}: POS sale vat = {po.get("vat")} and the receipt', (po.get('vat', 0) > 0) == on and ('VAT' in rc) == on, rc.replace('\n', ' | ')[-140:])
        a.evaluate("document.querySelectorAll('#modalRoot [data-close]').forEach(b=>b.click());go('reports')"); a.wait_for_timeout(900)
        check(f'{tag}: reports', ('VAT' in a.inner_text('#view')) == on)
        a.evaluate("go('settings')"); a.wait_for_timeout(600)
        hint = a.inner_text('#view')
        check(f'{tag}: Settings explains the VAT number', 'not registered for vat' in hint.lower() and 'vat number (trn)' in hint.lower())
        if not on:
            a.locator('input[data-k=trn]').scroll_into_view_if_needed(); a.wait_for_timeout(300)
            a.screenshot(path=f'{out}/vat-settings.png')
        a.context.close()
    check('no JS errors', not errs, '; '.join(errs)[:400])
    b.close()
for oid in made: api('DELETE', '/api/db/orders/' + oid, token=tok)
for pid, s in stock.items(): api('PATCH', '/api/db/products/' + pid, {'stock': s}, tok)
api('PATCH', '/api/db/settings/main', {'trn': trn0, 'vatRate': rate0, 'onlinePayments': pay0 or ['cod', 'card_on_delivery', 'link']}, tok)
print('ALL PASS' if ok else 'SOME FAILED')
