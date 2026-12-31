"""Автотесты «Курсы» (Playwright, Chromium).
Запуск всех:  python3 tools/tests/run_all.py
Поднимают локальный сервер приложения (порт 8780); данные бота подменяются (mockdata.py)."""
import os, sys, re, json, time, socket, subprocess
from datetime import datetime, timedelta
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
import mockdata

PORT = 8780
APP = f'http://localhost:{PORT}/index.html'
LAUNCHER = f'http://localhost:{PORT}/tools/tests/launcher_mock.html'
DATA = 'https://raw.githubusercontent.com/mrtekhnik/rates/main/'
SHOTS = os.path.join(HERE, 'shots')

results = []
def check(name, cond, info=''):
    results.append(bool(cond))
    print(('  ✓ ' if cond else '  ✗ ') + name + ('' if cond else f'  [{info}]'))

class Data:
    """Подмена raw.githubusercontent.com: файлы из mockdata + счётчик запросов, режим «нет сети»."""
    def __init__(self, files):
        self.files, self.hits, self.down = files, {}, False
    def handler(self, route):
        path = route.request.url.split(DATA, 1)[1].split('?')[0]
        self.hits[path] = self.hits.get(path, 0) + 1
        if self.down:
            return route.abort('internetdisconnected')
        if path in self.files:
            return route.fulfill(status=200, body=self.files[path], headers={'Content-Type': 'application/json',
                                                                              'Access-Control-Allow-Origin': '*'})
        return route.fulfill(status=404, body='404: Not Found', headers={'Access-Control-Allow-Origin': '*'})
    def attach(self, ctx):
        ctx.route(DATA + '**', self.handler)

def server():
    with socket.socket() as s:
        s.settimeout(0.3)
        if s.connect_ex(('127.0.0.1', PORT)) == 0:
            return None
    p = subprocess.Popen([sys.executable, '-m', 'http.server', str(PORT)], cwd=ROOT,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    return p

def fmt(v, d):
    s = f'{abs(v):,.{d}f}'.replace(',', '\u202f').replace('.', ',')
    return ('−' if v < 0 else '') + s

# считает pushState во время обработки popstate и сразу после (до конца этой задачи) — их быть не должно
PUSH_SPY = """window.__pushInPop=0;window.__inPop=false;
addEventListener('popstate',()=>{window.__inPop=true;setTimeout(()=>window.__inPop=false,0);},true);
{const ps=history.pushState.bind(history);history.pushState=function(...a){if(window.__inPop)window.__pushInPop++;return ps(...a);};}"""

def new_ctx(b, data, mobile=False, sw='block'):
    kw = dict(viewport={'width': 393, 'height': 851}, device_scale_factor=2.75, is_mobile=True, has_touch=True) \
        if mobile else dict(viewport={'width': 1280, 'height': 860})
    ctx = b.new_context(service_workers=sw, locale='ru-RU', timezone_id='Europe/Kyiv', **kw)
    data.attach(ctx)
    return ctx

def errors_of(page):
    errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    page.on('console', lambda m: m.type == 'error' and 'Failed to load resource' not in m.text and 'ERR_INTERNET' not in m.text and errs.append(m.text))
    return errs

def wait_tiles(page):
    page.wait_for_function("document.querySelectorAll('#tiles .tile').length===12 && !document.querySelector('#tiles .t-val').textContent.includes('—')", timeout=10000)

def svc(page):
    """Открыть настройки шестернёй и раскрыть все группы."""
    if page.locator('#s-svc').is_hidden():
        page.click('#gearBtn')
    for _ in range(10):
        loc = page.locator('#s-svc .card.coll:not(.is-open) .coll-h')
        if not loc.count():
            break
        loc.first.click()

def main():
    os.makedirs(SHOTS, exist_ok=True)
    srv = server()
    files = mockdata.build(skip_years=(2017,))
    latest = json.loads(files['latest.json'])
    L = {s['id']: s for s in latest['series']}
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()

            print('\n— Главная (ПК)')
            data = Data(files)
            ctx = new_ctx(b, data)
            page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page)
            check('название в шапке', page.inner_text('.topbar h1') == 'Курсы')
            check('12 плиток', page.locator('#tiles .tile').count() == 12)
            names = [x.strip() for x in page.locator('#tiles .t-name span:first-child').all_text_contents()]
            check('плитки по порядку', names == ['USD', 'EUR', 'EUR/USD', 'PLN', 'GBP', 'CHF', 'CNY', 'Золото', 'Серебро', 'BTC', 'ETH', 'USDT'], names)
            usd = page.locator('#tiles .tile').first
            check('плитки одинаковые: без заливки и цветных полосок', 'hero' not in usd.get_attribute('class') and page.evaluate("getComputedStyle(document.querySelector('#tiles .tile')).borderTopWidth") == '1px')
            check('USD = карта, продажа', usd.locator('.t-val').inner_text() == fmt(L['usd-card-sell']['value'], 2),
                  usd.locator('.t-val').inner_text())
            oz = page.locator('#tiles .tile[data-asset="gold"] .t-oz .t-bar-v').text_content()
            ozv = round(L['gold-nbu']['value'] / L['usd-nbu']['value'] * 31.1034768, 6)
            check('золото: строка «Унция, $» = грн/г / USD НБУ × 31,1035', oz.startswith(fmt(ozv, 2)) and '%' in oz, (oz, ozv))
            check('серебро: строка «Унция, $» есть', page.locator('#tiles .tile[data-asset="silver"] .t-oz').count() == 1)
            eu = page.locator('#tiles .tile[data-asset="eurusd"] .t-val').text_content()
            check('EUR/USD = курс евро НБУ / курс доллара НБУ, 4 знака', eu == fmt(round(L['eur-nbu']['value'] / L['usd-nbu']['value'], 6), 4), (eu, L['eur-nbu']['value'] / L['usd-nbu']['value']))
            check('EUR/USD — в свёрнутых «Валютах» скрыт (не главный)', not page.locator('#tiles .tile[data-asset="eurusd"]').is_visible())
            check('BTC без копеек', page.locator('#tiles .tile[data-asset="btc"]').locator('.t-val').inner_text() == fmt(L['btc-sell']['value'], 0))
            check('USDT 4 знака', page.locator('#tiles .tile[data-asset="usdt"]').locator('.t-val').text_content() == fmt(L['usdt-sell']['value'], 4))
            chg = usd.locator('.t-chg').inner_text()
            check('USD по карте — истории за сутки нет (карта с сегодняшнего дня): «—»', chg.strip() == '—', chg)
            # BTC: изменение к точке сутки назад
            btc = page.locator('#tiles .tile[data-asset="btc"]').locator('.t-chg').inner_text()
            check('изменение за сутки ▲/▼ и %', re.search(r'[▲▼=].*%', btc), btc)
            pts = []
            for k, v in files.items():
                if k.startswith('hourly/'):
                    for s_ in json.loads(v)['series']:
                        if s_['id'] == 'btc-sell': pts += s_['points']
            t_last = datetime.fromisoformat(L['btc-sell']['time'])
            prev = min(pts, key=lambda p_: abs((datetime.fromisoformat(p_[0]) - (t_last - timedelta(days=1))).total_seconds()))[1]
            pct = abs(L['btc-sell']['value'] - prev) / prev * 100
            exp = fmt(pct, 2 if pct < 0.1 else 1) + ' %'
            check('изменение BTC посчитано верно', exp in btc, f'{btc} ждали {exp}')
            gold = page.locator('#tiles .tile[data-asset="gold"]')
            check('шапка: «Обновлено»', page.inner_text('#sub').startswith('Обновлено'), page.inner_text('#sub'))
            check('метки «устарели» нет', page.locator('#staleBox').is_hidden())
            # блоки главной
            vis = lambda k: page.locator(f'#tiles .tile[data-asset="{k}"]').is_visible()
            check('блоки «Валюты», «Металлы», «Крипта»', all(page.locator(f'#card-{k}').is_visible() for k in ('fx', 'metal', 'crypto')))
            check('свёрнуто: видны USD и EUR, остальные валюты скрыты', vis('usd') and vis('eur') and not vis('pln') and not vis('cny'))
            check('свёрнуто: видны BTC и ETH, USDT скрыт', vis('btc') and vis('eth') and not vis('usdt'))
            check('в шапке «Валют» — какой курс: карта, продажа', page.inner_text('#cap-fx') == '· карта, продажа', page.inner_text('#cap-fx'))
            check('в шапке «Крипты» подписи нет', page.inner_text('#card-crypto .coll-h .grow') == 'КРИПТА' or page.text_content('#card-crypto .coll-h .grow').strip() == 'Крипта')
            # кнопка «раскрыть / свернуть все»
            check('кнопка «Раскрыть все» в шапке', page.is_visible('#foldBtn') and page.get_attribute('#foldBtn', 'title') == 'Раскрыть все')
            page.click('#foldBtn')
            check('раскрывает все блоки главной', page.locator('#s-home .card.hcoll:not(.is-open):not([hidden])').count() == 0 and page.get_attribute('#foldBtn', 'title') == 'Свернуть все')
            page.click('#foldBtn')
            check('и сворачивает все', page.locator('#s-home .card.hcoll.is-open').count() == 0 and page.get_attribute('#foldBtn', 'title') == 'Раскрыть все')
            check('интервал между «i» и треугольником', page.evaluate("getComputedStyle(document.querySelector('#card-fx .chev')).marginLeft") == '16px')
            check('пробел между треугольником и числом', '▼\u2009' in page.inner_text('#tiles') or '▲\u2009' in page.inner_text('#tiles'))
            gb = page.locator('#tiles .tile[data-asset="gold"] .t-bar:not(.t-oz)')
            check('золото: строка «Слиток 10 г: покупка / продажа»', gb.is_visible() and 'Слиток 10 г' in gb.inner_text() and fmt(L['gold-bank-buy']['value'], 2) in gb.inner_text() and fmt(L['gold-bank-sell']['value'], 2) in gb.inner_text(), gb.inner_text() if gb.count() else '')
            check('серебро: строка слитка', page.locator('#tiles .tile[data-asset="silver"] .t-bar:not(.t-oz)').is_visible())
            check('у валют строки слитка нет', page.locator('#tiles .tile[data-asset="usd"] .t-bar').count() == 0)
            check('металлы сворачиваются по общей схеме, в свёрнутом — золото и серебро', 'is-open' not in page.get_attribute('#card-metal', 'class') and vis('gold') and vis('silver') and page.locator('#card-metal .chev').is_visible())
            bl = lambda: page.evaluate("getComputedStyle(document.querySelector('#card-fx')).borderLeftColor")
            closed_c = bl()
            page.wait_for_function("document.querySelectorAll('#rows-fuel .tile').length>0")
            fv = [x for x in page.locator('#rows-fuel .tile').all() if x.is_visible()]
            check('топливо свёрнуто: А-95 и ДП', [x.get_attribute('data-asset') for x in fv] == ['fuel-a95', 'fuel-dp'], [x.get_attribute('data-asset') for x in fv])
            rv = [x.get_attribute('data-asset') for x in page.locator('#rows-rates .row').all() if x.is_visible()]
            check('ставки свёрнуты — без показателей', rv == [], rv)
            check('инфляция свёрнута — без показателей', not any(x.is_visible() for x in page.locator('#rows-cpi .row').all()))
            check('первый запуск — без стрелки «новые значения»', page.locator('#card-rates .h-mark').is_hidden() and page.locator('#card-cpi .h-mark').is_hidden())
            page.click('#card-fx .coll-h')
            check('нажатие на заголовок раскрывает блок', vis('pln') and vis('cny') and page.locator('#card-fx .chev').inner_text() == '▴')
            check('свёрнутый блок — полоса слева светлее раскрытого', closed_c != bl(), (closed_c, bl()))
            page.reload(); wait_tiles(page)
            check('раскрытие запоминается', vis('pln'))
            page.click('#card-fx .coll-h')
            check('повторное нажатие сворачивает', not vis('pln'))
            page.click('.info-btn[data-info=infoHome]')
            check('«i» у свёрнутого блока раскрывает его', vis('pln'))
            check('в «i» время обновления', 'Данные обновлены' in page.inner_text('#infoHome') and re.search(r'\d\d\.\d\d\.\d{4} \d\d:\d\d', page.inner_text('#infoHome')))
            page.screenshot(path=os.path.join(SHOTS, 'pc_home.png'))

            print('\n— График')
            page.locator('#tiles .tile[data-asset="eur"]').click()
            page.wait_for_function("+document.querySelector('#chart').dataset.n>0")
            check('плитка открывает график', page.locator('#s-chart').is_visible() and page.text_content('#chTitle') == 'EUR по карте, продажа', page.text_content('#chTitle'))
            check('раздел — выпадающий список «Валюты», разделы как на главной', page.input_value('#selGroup') == 'fx' and [o.text_content() for o in page.locator('#selGroup option').all()] == ['Валюты', 'Металлы', 'Крипта', 'Топливо', 'Ставки', 'Инфляция'])
            names = lambda: [b.text_content() for b in page.locator('#segAsset button').all()]
            check('в «Валютах» — три главных и «Ещё 4»', names() == ['USD', 'EUR', 'EUR/USD', 'Ещё 4'], names())
            page.click('#segAsset button[data-more]'); page.wait_for_timeout(200)
            check('«Ещё» раскрывает остальные валюты', names() == ['USD', 'EUR', 'EUR/USD', 'PLN', 'GBP', 'CHF', 'CNY', 'Меньше'], names())
            page.click('#segAsset button[data-v=pln]'); page.wait_for_timeout(200); page.click('#segAsset button[data-more]'); page.wait_for_timeout(200)
            check('«Меньше» при выбранной дополнительной — снова USD', names() == ['USD', 'EUR', 'EUR/USD', 'Ещё 4'] and page.evaluate('S.asset') == 'usd', (names(), page.evaluate('S.asset')))
            page.click('#segAsset button[data-v=eur]'); page.wait_for_timeout(200)
            # неактивные кнопки графика — в одном тоне
            bg = lambda sel: page.evaluate(f"getComputedStyle(document.querySelector('{sel}')).backgroundColor")
            check('неактивные кнопки графика — один фон', bg('#segAsset button:not(.on):not(.more)') == bg('#segPer button:not(.on)') == bg('#segSrc'), (bg('#segAsset button:not(.on):not(.more)'), bg('#segPer button:not(.on)'), bg('#segSrc')))
            check('выбранные — один цвет', bg('#segAsset button.on') == bg('#segPer button.on') == bg('#segSrc button.on'))
            bb = lambda sel: page.locator(sel).bounding_box()
            check('периоды — под графиком и ниже кнопок пунктов', bb('#segPer')['y'] > bb('#chart')['y'] + bb('#chart')['height'] - 1 and bb('#segPer button.on')['height'] < bb('#segAsset button.on')['height'], (bb('#segPer button.on'), bb('#segAsset button.on')))
            def per(k):
                page.click(f'#segPer button[data-v="{k}"]')
                page.wait_for_function(f"document.querySelector('#segPer .on').dataset.v==='{k}' && +document.querySelector('#chart').dataset.n>0")
                page.wait_for_timeout(300)
                return int(page.get_attribute('#chart', 'data-n'))
            na = per('all')
            check('карта «Всё» — только с сегодняшнего дня (одна точка, видна кружком)', na == 1 and page.locator('#chart circle[r="3.5"]').count() == 1, na)
            n7c = per('7')
            xs = page.evaluate("[...document.querySelectorAll('#chart text')].filter(t=>t.getAttribute('text-anchor')!=='end'||+t.getAttribute('y')>200).map(t=>t.textContent).filter(t=>/^\\d\\d\\.\\d\\d$/.test(t))")
            wk = (datetime.now() - timedelta(days=7)).strftime('%d.%m')
            check('7 дней при истории меньше недели — ось всё равно на неделю', wk in xs, (xs, wk))
            x0 = page.evaluate("+document.querySelector('#chart path').getAttribute('d').slice(1).split(',')[0]")
            w = page.evaluate("document.querySelector('#chart').clientWidth")
            check('линия только справа (история с сегодняшнего дня)', x0 > w * 0.75, (x0, w))
            page.click('#segSrc button[data-v="cash"]'); page.wait_for_timeout(300)
            check('касса', page.text_content('#chTitle') == 'EUR в кассе, продажа')
            n1 = per('1'); check('1 день — почасовые (~25 точек)', 23 <= n1 <= 26, n1)
            n7 = per('7'); check('7 дней — почасовые (~169)', 165 <= n7 <= 170, n7)
            n30 = per('30'); check('30 дней — дневные (~31)', 30 <= n30 <= 32, n30)
            # статистика за 30 дней — по закрытию дня
            dp = []
            for k, v in files.items():
                if k.startswith('daily/'):
                    for s_ in json.loads(v)['series']:
                        if s_['id'] == 'eur-cash-sell': dp += s_['points']
            end_day = L['eur-cash-sell']['time'][:10]
            start_day = (datetime.fromisoformat(end_day) - timedelta(days=30)).date().isoformat()
            vals = [p_[4] for p_ in sorted(dp) if start_day <= p_[0] <= end_day]
            st = lambda n: page.locator(f'.stat[data-stat="{n}"] .v').inner_text()
            check('мин за 30 дней', st('Мин') == fmt(min(vals), 2), (st('Мин'), fmt(min(vals), 2)))
            check('макс за 30 дней', st('Макс') == fmt(max(vals), 2), (st('Макс'), fmt(max(vals), 2)))
            check('среднее за 30 дней', st('Среднее') == fmt(sum(vals) / len(vals), 2), (st('Среднее'), fmt(sum(vals) / len(vals), 2)))
            check('изменение за период', '%' in st('Изменение'))
            hourly_hits = sum(v for k, v in data.hits.items() if k.startswith('hourly/'))
            check('для 30 дней почасовые не скачиваются (только 8 дней для недели)', hourly_hits <= 9, hourly_hits)
            n90 = per('90'); check('3 месяца — дневные (~93)', 90 <= n90 <= 94, n90)
            ny = per('365'); check('год — дневные, через границу лет', 360 <= ny <= 368, ny)
            na = per('all'); check('касса «Всё» — с 2020 года', page.evaluate("CH.pts[0][2]") == '01.01.2020' and na > 365 * 6, (na, page.evaluate("CH.pts[0][2]")))
            check('«Всё»: подписи оси — годы', page.evaluate("[...document.querySelectorAll('#chart text')].filter(t=>/^20\\d\\d$/.test(t.textContent)).length") >= 3)
            page.screenshot(path=os.path.join(SHOTS, 'pc_chart_all.png'))
            page.click('#segSrc button[data-v="nbu"]'); page.wait_for_timeout(600)
            check('НБУ «Всё» — с 2015 года', page.evaluate("CH.pts[0][2]") == '01.01.2015', page.evaluate("CH.pts[0][2]"))
            check('пропущенный год (404) — разрыв линии, без ошибки', page.evaluate("CH.pts.every(p=>!p[2].endsWith('2017'))") and page.get_attribute('#chart path', 'd').count('M') == 2)
            yh = {k: v for k, v in data.hits.items() if k.startswith('daily/')}
            # 31 декабря курс НБУ уже на 1 января — тогда запрашивается и файл следующего года
            ny = (datetime.now() + timedelta(days=1)).year
            check('годы с 2009 запрошены, каждый — один раз', set(yh) == {f'daily/{y}.json' for y in range(2009, ny + 1)} and all(v == 1 for v in yh.values()), yh)
            page.click('#segPer button[data-v="7"]'); page.wait_for_timeout(300)
            page.click('#segSrc button[data-v="cash"]'); page.wait_for_timeout(300)
            per('7')
            # наведение
            box = page.locator('#chart').bounding_box()
            page.mouse.move(box['x'] + box['width'] * 0.5, box['y'] + box['height'] * 0.5)
            check('наведение: значение и дата', page.locator('#tip').is_visible() and re.search(r'\d+,\d\d · \d\d\.\d\d \d\d:\d\d', page.inner_text('#tip')), page.inner_text('#tip'))
            page.screenshot(path=os.path.join(SHOTS, 'pc_chart.png'))
            page.mouse.move(5, 5)
            check('уход мыши прячет подсказку', page.locator('#tip').is_hidden())
            # переключатели
            page.click('#segSide button[data-v="buy"]'); page.wait_for_timeout(300)
            check('покупка', page.text_content('#chTitle') == 'EUR в кассе, покупка')
            page.click('#segSrc button[data-v="nbu"]'); page.wait_for_timeout(400)
            check('НБУ: без покупки/продажи', page.text_content('#chTitle') == 'EUR, НБУ' and page.locator('#segSide').is_hidden())
            n_nbu = int(page.get_attribute('#chart', 'data-n'))
            check('НБУ за 7 дней — по дням', 7 <= n_nbu <= 8, n_nbu)
            page.select_option('#selGroup', 'metal'); page.wait_for_timeout(200)
            check('в «Металлах» — только золото и серебро', [b.text_content() for b in page.locator('#segAsset button').all()] == ['Золото', 'Серебро'])
            page.click('#segAsset button[data-v="gold"]'); page.wait_for_timeout(300)
            check('золото: НБУ / Слиток, без покупки/продажи для НБУ', page.locator('#segSrc').is_visible() and page.locator('#segSide').is_hidden() and page.text_content('#chTitle') == 'Золото, НБУ')
            page.select_option('#selGroup', 'crypto'); page.wait_for_timeout(200); page.click('#segAsset button[data-v="btc"]'); page.wait_for_timeout(300)
            check('BTC: покупка/продажа', page.locator('#segSide').is_visible() and page.locator('#segSrc').is_hidden())
            page.click('.info-btn[data-info=infoChart]')
            ic = page.inner_text('#infoChart')
            check('биржа не названа', 'Kraken' not in page.content() and 'kraken' not in page.content().lower())
            check('в «i» графика — время обновления', 'Обновлено' in ic)

            print('\n— Топливо, ставки, инфляция')
            page.click('#tabs button[data-tab=home]'); wait_tiles(page)
            for k in ('rates', 'cpi'):
                if 'is-open' not in page.get_attribute(f'#card-{k}', 'class'): page.click(f'#card-{k} .coll-h')
            page.wait_for_function("document.querySelectorAll('#rows-rates .row').length===4")
            check('плашка «Топливо»: 5 видов', page.locator('#rows-fuel .tile').count() == 5)
            check('плитки топлива — как остальные (та же сетка, с единицей)', page.locator('#rows-fuel .t-unit').first.inner_text() == 'грн/л' and page.evaluate("getComputedStyle(document.querySelector('#rows-fuel')).display==='grid'&&Math.max(...[...document.querySelectorAll('#rows-fuel .tile')].map(t=>t.offsetWidth))>=150"), page.evaluate("[getComputedStyle(document.querySelector('#rows-fuel')).display,innerWidth]"))
            check('блок «Ставки»: 4 ряда', page.locator('#rows-rates .row').count() == 4)
            check('блок «Инфляция»: 2 ряда', page.locator('#rows-cpi .row').count() == 2)
            check('ДП+ нет в latest.json — не показан', 'ДП+' not in page.inner_text('#rows-fuel'))
            kr = page.locator('#rows-rates .row').first.inner_text()
            since = (datetime.now() - timedelta(days=54)).strftime('%d.%m.%Y')
            check('учётная: с даты решения и изменение в п.п.', since in kr and '▲\u20090,50 п.п.' in kr, kr)
            ci = page.locator('#rows-cpi .row').first.inner_text()
            check('инфляция: изменение в п.п.', 'п.п.' in ci and '%' in ci, ci)
            check('месяц инфляции — в заголовке блока', re.search(r'(январь|февраль|март|апрель|май|июнь|июль|август|сентябрь|октябрь|ноябрь|декабрь) \d{4}', page.inner_text('#date-cpi')))
            page.screenshot(path=os.path.join(SHOTS, 'pc_home_econ.png'), full_page=True)
            page.locator('#rows-cpi .row').first.click()
            page.wait_for_function("CH&&CH.id==='cpi-yoy'")
            check('ряд открывает график своей группы', page.input_value('#selGroup') == 'cpi' and page.text_content('#segAsset .on') == 'За год')
            check('помесячные: периоды 3 мес / Год / Всё', page.locator('#segPer').inner_text().split() == ['3', 'мес', 'Год', 'Всё'], page.locator('#segPer').inner_text())
            page.click('#segPer button[data-v="365"]'); page.wait_for_timeout(400)
            n = int(page.get_attribute('#chart', 'data-n'))
            check('год по месяцам — 13 точек, без промежуточных', n == 13, n)
            check('подпись точки — месяц', re.search(r'^[а-я]+ \d{4}$', page.evaluate("CH.pts[0][2]")), page.evaluate("CH.pts[0][2]"))
            check('«с ноября…» — родительный падеж', page.locator('.stat[data-stat="Изменение"] .d').inner_text().split()[1].endswith(('я', 'а')), page.locator('.stat[data-stat="Изменение"] .d').inner_text())
            page.click('#segPer button[data-v=all]'); page.wait_for_timeout(500)
            check('инфляция «Всё» — с 12.2009; разрыв только на пропущенном 2017 годе', page.evaluate("CH.pts[0][2]") == 'декабрь 2009' and page.get_attribute('#chart path', 'd').count('M') == 2, page.get_attribute('#chart path', 'd').count('M'))
            page.select_option('#selGroup', 'fx'); page.click('#segAsset button[data-v=eurusd]'); page.click('#segPer button[data-v=all]'); page.wait_for_timeout(700)
            check('график EUR/USD: по НБУ с 2015, без переключателей', page.text_content('#chTitle') == 'EUR/USD, НБУ' and page.evaluate("CH.pts[0][2]") == '01.01.2015' and page.locator('#segSrc').is_hidden() and page.locator('#segSide').is_hidden(), (page.text_content('#chTitle'), page.evaluate("CH.pts[0][2]")))
            check('EUR/USD: точки — отношение курсов', abs(page.evaluate("CH.pts[CH.pts.length-1][1]") - round(L['eur-nbu']['value'] / L['usd-nbu']['value'], 6)) < 1e-9)
            page.select_option('#selGroup', 'metal'); page.click('#segAsset button[data-v=gold]'); page.click('#segSrc button[data-v=oz]'); page.click('#segPer button[data-v=all]'); page.wait_for_timeout(700)
            check('график золота в $/унц по дням с 2015', page.text_content('#chTitle') == 'Золото, $ за унцию' and page.evaluate("CH.pts[0][2]") == '01.01.2015' and page.locator('#segSide').is_hidden(), (page.text_content('#chTitle'), page.evaluate("CH.pts[0][2]")))
            check('$/унц: последняя точка = расчёт', abs(page.evaluate("CH.pts[CH.pts.length-1][1]") - round(L['gold-nbu']['value'] / L['usd-nbu']['value'] * 31.1034768, 6)) < 1e-6)
            page.click('#segSrc button[data-v=nbu]')
            page.select_option('#selGroup', 'metal'); page.click('#segAsset button[data-v=gold]'); page.wait_for_timeout(300)
            check('золото на графике: НБУ / $/унц / Слиток', page.locator('#segSrc').inner_text().split() == ['НБУ', '$/унц', 'Слиток'] and page.locator('#segSide').is_hidden())
            page.click('#segSrc button[data-v=bank]'); page.click('#segSide button[data-v=sell]'); page.click('#segPer button[data-v="1"]'); page.wait_for_function("+document.querySelector('#chart').dataset.n>=1", timeout=5000)
            check('слиток: покупка / продажа и почасовой график (история слитка в тестовых данных — с сегодня, ночью точка одна)', page.locator('#segSide').is_visible() and page.text_content('#chTitle') == 'Золото, слиток 10 г, банк продаёт' and int(page.get_attribute('#chart', 'data-n')) >= 1, page.text_content('#chTitle'))
            page.click('#segSide button[data-v=buy]'); page.wait_for_timeout(300)
            check('слиток: банк покупает', page.text_content('#chTitle') == 'Золото, слиток 10 г, банк покупает')
            page.click('.info-btn[data-info=infoChart]') if page.locator('#infoChart').is_hidden() else None
            check('источник — ПриватБанк', 'Источник: ПриватБанк.' in page.inner_text('#infoChart'))
            page.click('#segSrc button[data-v=nbu]'); page.wait_for_timeout(200)
            page.select_option('#selGroup', 'rates'); page.click('#segAsset button[data-v="ovdp-1y"]'); page.wait_for_timeout(500)
            check('ОВДП по аукционам — линия без разрывов', page.get_attribute('#chart path', 'd').count('M') == 1)
            page.select_option('#selGroup', 'fuel'); page.wait_for_timeout(300)
            check('у топлива нет периода «1 д»', page.locator('#segPer button[data-v="1"]').count() == 0)
            page.click('#segPer button[data-v="30"]'); page.wait_for_timeout(500)
            n = int(page.get_attribute('#chart', 'data-n'))
            check('топливо 30 дней — рабочие дни, выходные без разрыва', 20 <= n <= 23 and page.get_attribute('#chart path', 'd').count('M') == 1, n)
            page.screenshot(path=os.path.join(SHOTS, 'pc_chart_fuel.png'))
            # выключение рядов
            svc(page)
            page.click('#showBox input[data-v="fuel-a95"]'); page.click('#showBox input[data-v="pln"]')
            page.click('#showBox input[data-v="gold-bank"]'); page.click('#showBox input[data-v="silver-oz"]')
            page.click('#showBox input[data-v="cpi-yoy"]'); page.click('#showBox input[data-v="cpi-mom"]')
            check('флажок снят', not page.is_checked('#showBox input[data-v="pln"]'))
            page.click('#tabs button[data-tab=home]')
            page.wait_for_function("document.querySelectorAll('#tiles .tile').length===11")
            check('выключенная плитка не показана', 'PLN' not in page.inner_text('#tiles'))
            page.wait_for_function("!document.querySelector('#tiles .tile[data-asset=silver] .t-oz')")
            check('выключенный слиток не показан', page.locator('#tiles .tile[data-asset="gold"] .t-bar:not(.t-oz)').count() == 0 and page.locator('#tiles .tile[data-asset="silver"] .t-bar:not(.t-oz)').count() == 1, page.evaluate("[...document.querySelectorAll('#tiles-metal .tile')].map(t=>t.dataset.asset+':'+t.querySelectorAll('.t-bar').length)"))
            check('выключенная «Унция, $» не показана', page.locator('#tiles .tile[data-asset="silver"] .t-oz').count() == 0 and page.locator('#tiles .tile[data-asset="gold"] .t-oz').count() == 1)
            page.wait_for_function("document.querySelectorAll('#rows-fuel .tile').length===4")
            check('выключенный вид топлива не показан', 'А-95\n' not in page.inner_text('#rows-fuel') + '\n' and page.locator('#rows-fuel .tile').count() == 4)
            page.wait_for_function("document.querySelector('#card-cpi').hidden")
            check('всё выключено — блок «Инфляция» скрыт', page.locator('#card-cpi').is_hidden())
            page.click('#tabs button[data-tab=chart]')
            check('и в графике группы нет', page.locator('#selGroup option[value=cpi]').count() == 0)
            svc(page)
            for k in ('fuel-a95', 'pln', 'cpi-yoy', 'cpi-mom', 'gold-bank', 'silver-oz'): page.click(f'#showBox input[data-v="{k}"]')
            S_ = page.evaluate("S.group='kursy',S.asset='eur',S.per='7',saveS(),1")   # старое значение группы — должно открыться «Валюты»

            print('\n— Настройки: шестерня и группы')
            check('«Показывать»: группы как разделы главной', [x.text_content() for x in page.locator('#showBox .set-title').all()] == ['Валюты', 'Металлы', 'Крипта', 'Топливо', 'Ставки', 'Инфляция'], [x.text_content() for x in page.locator('#showBox .set-title').all()])
            page.click('#tabs button[data-tab=chart]'); page.evaluate("S.open={};saveS()")
            check('открытая вкладка — белая кнопка', page.evaluate("getComputedStyle(document.querySelector('#tabs button.on')).backgroundColor") == 'rgb(255, 255, 255)')
            check('вкладки — «Главная», «График», «Расчёты»', page.locator('#tabs button').all_inner_texts() == ['Главная', 'График', 'Расчёты'], page.locator('#tabs button').all_inner_texts())
            page.click('#gearBtn')
            check('шестерня открывает настройки', page.locator('#s-svc').is_visible() and page.inner_text('#sub') == 'Настройки' and 'on' in page.get_attribute('#gearBtn', 'class'))
            check('группы свёрнуты, полоса слева светлее', page.locator('#s-svc .card.coll.is-open').count() == 0 and page.evaluate("getComputedStyle(document.querySelector('#s-svc .card')).borderLeftColor") != page.evaluate("getComputedStyle(document.querySelector('#s-home .card')).borderLeftColor"))
            page.click('#s-svc .coll-h[data-k=view]')
            check('нажатие раскрывает группу, полоса тёмная', page.locator('#s-svc .card.coll.is-open').count() == 1 and page.is_visible('#selTheme') and page.evaluate("getComputedStyle(document.querySelector('#s-svc .card.is-open')).borderLeftColor") == page.evaluate("getComputedStyle(document.querySelector('#s-home .card')).borderLeftColor"))
            page.click('#s-svc .coll-h[data-k=tiles] .info-btn')
            check('«i» у свёрнутой группы раскрывает её', page.locator('#s-svc .card.coll[data-k=tiles]').get_attribute('class').count('is-open') == 1)
            check('все настройки — выпадающие списки', page.locator('#s-svc .seg').count() == 0 and page.locator('#s-svc select').count() == 8, page.locator('#s-svc select').count())
            page.reload(); page.wait_for_timeout(400)
            check('после перезапуска — «Главная» (вкладка не восстанавливается)', page.locator('#s-home').is_visible() and page.locator('#s-svc').is_hidden())
            page.click('#tabs button[data-tab=chart]'); page.click('#gearBtn')
            check('раскрытые группы запоминаются', page.locator('#s-svc .card.coll.is-open').count() == 2)
            check('«О приложении» не сворачивается, в нём состояние данных', page.locator('#cardAbout .coll-h').count() == 0 and page.is_visible('#checkUpdBtn') and 'Обновлены' in page.inner_text('#aboutBox'))
            page.click('#s-svc .coll-h[data-k=view]'); page.click('#s-svc .coll-h[data-k=tiles]')
            page.click('#gearBtn'); page.wait_for_function("!document.querySelector('#s-chart').hidden")
            check('повторное нажатие шестерни — назад, где был', page.locator('#s-chart').is_visible())
            check('на графике кнопки «раскрыть/свернуть» нет', page.locator('#foldBtn').is_hidden())
            page.click('#gearBtn'); page.click('#foldBtn')
            check('в настройках раскрывает все группы', page.locator('#s-svc .card.coll:not(.is-open)').count() == 0)
            page.click('#foldBtn')
            check('и сворачивает', page.locator('#s-svc .card.coll.is-open').count() == 0)
            page.click('#gearBtn')

            print('\n— Сервис')
            svc(page)
            about = page.inner_text('#aboutBox')
            check('«Версия x.y от дд.мм.гггг»', re.search(r'Версия \d+\.\d+ от \d\d\.\d\d\.\d{4}', about), about)
            last = page.evaluate("document.querySelector('#aboutBox').lastElementChild.textContent")
            check('авторство последней строкой', last == '© 2026 Сергей Добычин. Все права защищены.', last)
            check('кнопка «Проверить обновления»', page.locator('#checkUpdBtn').inner_text() == 'Проверить обновления')
            # настройки вида — как в «Накоплениях»
            css = lambda v: page.evaluate(f"getComputedStyle(document.documentElement).getPropertyValue('{v}').trim()")
            page.select_option('#selHead', 'large')
            check('заголовки «Крупные» — 15.5 px', css('--h2') == '15.5px', css('--h2'))
            page.select_option('#selContrast', 'max')
            check('контраст текста «Максимальный»', css('--ink').lower() in ('#000', '#000000'), css('--ink'))
            page.select_option('#selWc', 'high')
            check('контраст окон «Повышенный»', css('--pline').lower() == '#8c9cb5', css('--pline'))
            page.select_option('#selShadow', 's2')
            check('тень окон у карточек', page.evaluate("getComputedStyle(document.querySelector('#s-svc .card')).boxShadow") != 'none')
            check('6 фонов светлой темы', page.locator('#bgSwatches .swatch').count() == 6)
            page.locator('#bgSwatches .swatch').nth(2).click()
            check('фон «Тёплый»', css('--bg').lower() == '#f5f1e8' and page.get_attribute('#bgSwatches .swatch >> nth=2', 'aria-pressed') == 'true', css('--bg'))
            check('кнопки темнее выбранного фона', page.evaluate("getComputedStyle(document.querySelector('#bgReset')).backgroundColor") != 'rgb(218, 223, 230)')
            page.fill('#bgColor', '#ddeeff'); page.dispatch_event('#bgColor', 'change')
            check('свой цвет фона', css('--bg').lower() == '#ddeeff', css('--bg'))
            page.screenshot(path=os.path.join(SHOTS, 'pc_svc_view.png'), full_page=True)
            page.reload(); page.wait_for_timeout(500)
            check('настройки вида сохраняются', css('--bg').lower() == '#ddeeff' and css('--h2') == '15.5px' and page.evaluate("document.documentElement.dataset.shadow") == 's2')
            svc(page)
            page.select_option('#selTheme', 'dark')
            check('в тёмной теме — свои фоны (свой цвет светлой не мешает)', css('--bg').lower() == '#10151b' and page.locator('#bgSwatches .swatch').first.get_attribute('title') == 'Графит', css('--bg'))
            page.locator('#bgSwatches .swatch').nth(2).click()
            check('тёмный фон «Тёмно-синий»', css('--bg').lower() == '#0b1426')
            page.select_option('#selTheme', 'light')
            check('светлая тема помнит свой фон', css('--bg').lower() == '#ddeeff')
            page.click('#bgReset')
            check('«Сбросить» — фон по умолчанию', css('--bg').lower() == '#f2f4f7', css('--bg'))
            page.select_option('#selHead', 'medium'); page.select_option('#selContrast', 'normal'); page.select_option('#selWc', 'normal'); page.select_option('#selShadow', 'none')
            page.select_option('#selTheme', 'dark')
            check('тёмная тема', page.evaluate("document.documentElement.dataset.theme") == 'dark')
            page.select_option('#selFont', '1.2')
            check('размер шрифта', page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fs').trim()") == '1.2')
            page.select_option('#selTileSrc', 'cash')
            page.click('#tabs button[data-tab=home]'); wait_tiles(page)
            page.wait_for_function("document.querySelector('#tiles .tile').dataset.sid==='usd-cash-sell'")
            check('плитки по настройке: касса', page.locator('#tiles .tile').first.locator('.t-val').inner_text() == fmt(L['usd-cash-sell']['value'], 2))
            page.screenshot(path=os.path.join(SHOTS, 'pc_home_dark.png'))
            check('нет ошибок JS', not errs, errs)

            print('\n— Повторный запуск (кэш и редкая проверка)')
            before = dict(data.hits)
            page.reload(); wait_tiles(page)
            page.wait_for_timeout(800)
            check('latest.json не запрашивается чаще раза в 30 мин', data.hits.get('latest.json') == before.get('latest.json'), (before.get('latest.json'), data.hits.get('latest.json')))
            check('настройки сохранились', page.evaluate("document.documentElement.dataset.theme") == 'dark')
            page.click('#tabs button[data-tab=chart]')
            page.click('#segPer button[data-v="7"]'); page.wait_for_timeout(800)
            old = [k for k in data.hits if k.startswith('hourly/') and k < 'hourly/' + (datetime.now() - timedelta(days=2)).date().isoformat()]
            check('старые почасовые не перекачиваются', all(data.hits[k] == 1 for k in old), {k: data.hits[k] for k in old if data.hits[k] != 1})
            page.click('#segPer button[data-v="all"]'); page.wait_for_timeout(800)
            past = {k: v for k, v in data.hits.items() if k.startswith('daily/') and k < f'daily/{datetime.now().year - 1}'}
            check('прошлые годы после перезапуска не перекачиваются', past and all(v == 1 for v in past.values()), past)
            page.click('#refreshBtn'); page.wait_for_timeout(800)
            check('кнопка «Обновить» проверяет сразу', data.hits.get('latest.json') == before.get('latest.json', 0) + 1)

            print('\n— Нет сети')
            data.down = True
            page.evaluate("localStorage.removeItem('kursy-lastCheck')")
            page.reload(); page.click('#tabs button[data-tab=home]'); wait_tiles(page)
            page.wait_for_timeout(600)
            check('при ошибке сети — данные из кэша', page.locator('#tiles .tile').count() == 12)
            page.click('#tabs button[data-tab=chart]'); page.wait_for_timeout(600)
            check('график из кэша без сети', int(page.get_attribute('#chart', 'data-n')) > 0)
            page.click('#refreshBtn'); page.wait_for_timeout(500)
            check('сообщение «нет связи»', 'Нет связи' in page.inner_text('#toast'), page.inner_text('#toast'))
            ctx.close()

            print('\n— Данные устарели')
            d2 = Data(mockdata.build(updated_shift_h=50))
            ctx = new_ctx(b, d2); page = ctx.new_page()
            page.goto(APP); wait_tiles(page)
            check('метка «Данные устарели»', page.locator('#staleBox').is_visible() and 'Данные устарели' in page.inner_text('#staleBox'))
            check('в шапке — «устарели» и время', page.inner_text('#sub').startswith('Данные устарели'))
            ctx.close()

            print('\n— Бот дописал текущий год (как 21.12 в 00:10) и задержка raw-сервера')
            import json as _j
            y = datetime.now().year
            full = mockdata.build()
            fl = _j.loads(full['latest.json'])   # запись бота — 2 минуты назад (не зависит от времени запуска тестов)
            fl['updated'] = (datetime.now(mockdata.KYIV) - timedelta(minutes=2)).replace(microsecond=0).isoformat()
            full['latest.json'] = _j.dumps(fl, ensure_ascii=False)
            old = dict(full)
            dj = _j.loads(old[f'daily/{y}.json'])
            for s_ in dj['series']: s_['points'] = s_['points'][-1:]       # до записи — только последний день
            old[f'daily/{y}.json'] = _j.dumps(dj, ensure_ascii=False)
            lj = _j.loads(old['latest.json']); lj['updated'] = (datetime.fromisoformat(lj['updated']) - timedelta(hours=6)).isoformat()
            old['latest.json'] = _j.dumps(lj, ensure_ascii=False)
            d5 = Data(old)
            ctx = new_ctx(b, d5); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page)
            page.locator('#tiles .tile').first.click(); page.click('#segSrc button[data-v="cash"]')
            page.click('#segPer button[data-v="30"]'); page.wait_for_timeout(700)
            check('до записи бота — одна точка за 30 дней', page.get_attribute('#chart', 'data-n') == '1')
            # запись бота: новый latest.json, но raw-сервер ещё отдаёт старый daily
            d5.files = dict(old); d5.files['latest.json'] = full['latest.json']
            page.click('#refreshBtn'); page.wait_for_timeout(900)
            check('сразу после записи — старая копия с сервера', page.get_attribute('#chart', 'data-n') == '1')
            d5.files = full
            page.click('#segPer button[data-v="90"]'); page.click('#segPer button[data-v="30"]'); page.wait_for_timeout(600)
            check('в течение 5 мин повторно не скачивается', page.get_attribute('#chart', 'data-n') == '1')
            # прошло 6 минут с прошлой загрузки
            page.evaluate("""(async()=>{const k='daily/'+new Date().getFullYear()+'.json';const c=await idbGet(k);c.t-=6*60*1000;await idbPut(k,c);})()""")
            page.click('#segPer button[data-v="90"]'); page.click('#segPer button[data-v="30"]'); page.wait_for_timeout(800)
            n = int(page.get_attribute('#chart', 'data-n'))
            check('через 5 мин текущий год перечитан — история за месяц', 30 <= n <= 32, n)
            hits = d5.hits.get(f'daily/{y}.json')
            check('текущий год скачан 3 раза (до записи, сразу после, повторно)', hits == 3, hits)
            check('прошлые годы при этом не перекачивались', all(v == 1 for k, v in d5.hits.items() if k.startswith('daily/') and k < f'daily/{y - 1}'))
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— 7 дней: почасовые только с недавнего дня, остальное — из daily/')
            f6 = mockdata.build()
            first_h = (datetime.now() - timedelta(days=1)).date().isoformat()
            f6 = {k: v for k, v in f6.items() if not k.startswith('hourly/') or k >= 'hourly/' + first_h}
            d6 = Data(f6)
            ctx = new_ctx(b, d6); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page)
            page.locator('#tiles .tile').first.click(); page.click('#segSrc button[data-v="cash"]')
            page.click('#segPer button[data-v="7"]'); page.wait_for_timeout(900)
            pts = page.evaluate("CH.pts.map(p=>[p[2],p[3]])")
            dly = [p_[0] for p_ in pts if p_[1]]
            hrs = [p_ for p_ in pts if not p_[1]]
            check('дни без hourly — точки close из daily/', 5 <= len(dly) <= 7, dly)
            check('почасовые точки за дни с файлом', len(hrs) >= 20, len(hrs))
            hdays = {datetime.now().strftime('%d.%m'), (datetime.now() - timedelta(days=1)).strftime('%d.%m')}
            check('на стыке без дублей: за день с hourly дневной точки нет', not any(d_[:5] in hdays for d_ in dly), dly)
            check('линия непрерывная (стык daily → hourly без разрыва)', page.get_attribute('#chart path', 'd').count('M') == 1)
            dp = {p_[0]: p_[4] for k, v in f6.items() if k.startswith('daily/') for s_ in json.loads(v)['series'] if s_['id'] == 'usd-cash-sell' for p_ in s_['points']}
            first = page.evaluate("CH.pts[0]")
            iso = f"{first[2][6:10]}-{first[2][3:5]}-{first[2][0:2]}"
            # первая точка может быть прижата к началу периода (если 16:00 того дня раньше начала) — её не считаем
            hr = page.evaluate("CH.pts.filter((p,i)=>p[3]&&!(i===0&&p[0]===CH.range[0])).map(p=>kp(p[0]).hour+':'+kp(p[0]).minute)")
            check('дневные точки — в 16:00 по Киеву', hr and all(h == '16:00' for h in hr), hr)
            check('летом тоже 16:00 (UTC+3)', page.evaluate("kp(dayPt('2026-07-15')).hour") == '16' and page.evaluate("kp(dayPt('2026-01-15')).hour") == '16')
            check('значение дневной точки = close за этот день', abs(dp.get(iso, -1) - first[1]) < 1e-9, (first, dp.get(iso)))
            box = page.locator('#chart').bounding_box()
            page.mouse.move(box['x'] + 60, box['y'] + box['height'] * 0.5)
            check('подсказка у дневной точки — дата без времени', re.search(r'· \d\d\.\d\d\.\d{4}$', page.inner_text('#tip')), page.inner_text('#tip'))
            page.click('#segSrc button[data-v="nbu"]'); page.wait_for_timeout(500)
            hh = sum(v for k, v in d6.hits.items() if k.startswith('hourly/'))
            page.click('#segPer button[data-v="1"]'); page.click('#segPer button[data-v="7"]'); page.wait_for_timeout(500)
            check('НБУ на 7 днях — только daily/, почасовые не запрашиваются', sum(v for k, v in d6.hits.items() if k.startswith('hourly/')) == hh and all(p_[3] for p_ in page.evaluate("CH.pts")))
            page.screenshot(path=os.path.join(SHOTS, 'pc_chart_7d_mixed.png'))
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— «Ставки», «Инфляция»: стрелка новых значений')
            f7 = mockdata.build()
            d7 = Data(f7)
            ctx = new_ctx(b, d7); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page); page.wait_for_function("document.querySelectorAll('#rows-rates .row').length===4")
            check('первый запуск — стрелок нет', page.locator('#card-rates .h-mark').is_hidden())
            lj = json.loads(f7['latest.json'])
            for s_ in lj['series']:
                if s_['id'] == 'key-rate': s_['value'] = s_['value'] + 0.5
                if s_['id'] == 'cpi-yoy': s_['value'] = s_['value'] - 0.3
            lj['updated'] = (datetime.now(mockdata.KYIV) - timedelta(minutes=1)).replace(microsecond=0).isoformat()
            d7.files = dict(f7); d7.files['latest.json'] = json.dumps(lj, ensure_ascii=False)
            page.click('#refreshBtn'); page.wait_for_timeout(1200)
            check('учётная выросла — ▲ в шапке «Ставок»', page.locator('#card-rates .h-mark').is_visible() and page.inner_text('#card-rates .h-mark') == '▲')
            check('инфляция снизилась — ▼ в шапке «Инфляции»', page.locator('#card-cpi .h-mark').is_visible() and page.inner_text('#card-cpi .h-mark') == '▼')
            page.screenshot(path=os.path.join(SHOTS, 'phone_marks.png'))
            page.click('#card-rates .coll-h')
            check('раскрыл — стрелка пропала', page.locator('#card-rates .h-mark').is_hidden())
            page.click('#card-rates .coll-h'); page.reload(); wait_tiles(page); page.wait_for_timeout(600)
            check('после просмотра стрелка не возвращается', page.locator('#card-rates .h-mark').is_hidden() and page.locator('#card-cpi .h-mark').is_visible())
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— Пропуск в данных (как в настоящем daily/2026.json)')
            f4 = mockdata.build()
            import json as _j
            y = datetime.now().year
            dj = _j.loads(f4[f'daily/{y}.json'])
            for s_ in dj['series']: s_['points'] = s_['points'][-2:] if s_['id'].endswith('-nbu') else s_['points'][-1:]   # в текущем году — только последние дни
            f4[f'daily/{y}.json'] = _j.dumps(dj, ensure_ascii=False)
            f4 = {k: v for k, v in f4.items() if not k.startswith('hourly/') or k >= 'hourly/' + datetime.now().date().isoformat()}
            d4 = Data(f4)
            ctx = new_ctx(b, d4); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page); page.wait_for_timeout(500)
            g = page.locator('#tiles .tile[data-asset="gold"]').locator('.t-chg').inner_text()
            check('после пропуска — не сравнивать с давним днём', g.strip() != '—' and '%' in g, g)
            bt = page.locator('#tiles .tile[data-asset="btc"]').locator('.t-chg').inner_text()
            check('крипта без вчерашних данных — «—»', bt.strip() == '—', bt)
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— Первый запуск без сети')
            d3 = Data(files); d3.down = True
            ctx = new_ctx(b, d3); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); page.wait_for_timeout(1200)
            check('понятное сообщение, приложение не сломано', 'Данных пока нет' in page.inner_text('#staleBox') and page.inner_text('.topbar h1') == 'Курсы')
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— Телефон')
            data = Data(files)
            ctx = new_ctx(b, data, mobile=True); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page)
            ow = lambda: page.evaluate("document.documentElement.scrollWidth>innerWidth+1")
            check('главная без горизонтальной прокрутки', not ow())
            page.screenshot(path=os.path.join(SHOTS, 'phone_home.png'))
            page.locator('#tiles .tile').first.tap()
            page.wait_for_function("+document.querySelector('#chart').dataset.n>0")
            check('график без горизонтальной прокрутки', not ow())
            box = page.locator('#chart').bounding_box()
            page.touchscreen.tap(box['x'] + box['width'] * 0.7, box['y'] + box['height'] * 0.5)
            check('касание: значение и дата', page.locator('#tip').is_visible())
            page.screenshot(path=os.path.join(SHOTS, 'phone_chart.png'), full_page=True)
            svc(page)
            check('сервис без горизонтальной прокрутки', not ow())
            page.screenshot(path=os.path.join(SHOTS, 'phone_svc.png'), full_page=True)
            page.select_option('#selTheme', 'dark'); page.select_option('#selFont', '1.2')
            page.click('#tabs button[data-tab=chart]'); page.wait_for_timeout(400)
            check('крупный шрифт без прокрутки вбок', not ow())
            page.screenshot(path=os.path.join(SHOTS, 'phone_chart_dark.png'), full_page=True)
            page.click('#tabs button[data-tab=home]'); wait_tiles(page)
            check('крупный шрифт: главная без прокрутки вбок', not ow())
            page.screenshot(path=os.path.join(SHOTS, 'phone_home_dark.png'))
            svc(page); page.select_option('#selTileSide', 'both')
            page.click('#tabs button[data-tab=home]')
            page.wait_for_function("document.querySelector('#tiles .t-val.both')")
            check('«Оба»: в шапке «Валют» покупка/продажа не подписаны', page.inner_text('#cap-fx') == '· карта', page.inner_text('#cap-fx'))
            tv = page.locator('#tiles .tile').first.locator('.t-val').inner_text()
            check('«Оба»: покупка / продажа на плитке', tv.replace('\n', '') == fmt(L['usd-card-buy']['value'], 2) + '/' + fmt(L['usd-card-sell']['value'], 2), tv)
            check('«Оба»: крипта одним числом (продажа)', 'both' not in page.locator('#tiles .tile[data-asset="btc"]').locator('.t-val').get_attribute('class') and page.locator('#tiles .tile[data-asset="btc"]').get_attribute('data-sid') == 'btc-sell' )
            check('«Оба»: золото одним числом', 'both' not in page.locator('#tiles .tile[data-asset="gold"]').locator('.t-val').get_attribute('class'))
            clipped = page.evaluate("[...document.querySelectorAll('#tiles .t-val')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.textContent)")
            check('«Оба»: числа не обрезаются (крупный шрифт)', not clipped, clipped)
            page.screenshot(path=os.path.join(SHOTS, 'phone_home_both.png'))
            page.locator('#tiles .tile[data-asset="btc"]').click()
            page.wait_for_function("document.querySelector('#segSide .on')")
            check('«Оба»: плитка открывает график в «Оба»', page.text_content('#segSide .on') == 'Оба')
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— Офлайн-запуск (сервис-воркер)')
            data = Data(files)
            ctx = new_ctx(b, data, sw='allow'); page = ctx.new_page()
            page.goto(APP); wait_tiles(page)
            page.evaluate("navigator.serviceWorker.ready")
            page.reload(); wait_tiles(page)
            check('сервис-воркер управляет страницей', page.evaluate("!!navigator.serviceWorker.controller"))
            keys = page.evaluate("caches.keys()")
            check('кэш со своим префиксом', keys and all(k.startswith('kursy-') for k in keys), keys)
            data.down = True; ctx.set_offline(True)
            page.reload(); wait_tiles(page)
            check('без сети открывается с данными', page.inner_text('.topbar h1') == 'Курсы' and page.locator('#tiles .tile').count() == 12)
            ctx.set_offline(False)
            ctx.close()

            print('\n— Мини-графики, «= 0 %», касание графика')
            data = Data(files)
            ctx = new_ctx(b, data, mobile=True); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page)
            page.wait_for_function("![...document.querySelectorAll('#tiles .t-spark,#rows-fuel .t-spark')].some(s=>!s.querySelector('path'))", timeout=10000)   # все мини-графики дорисованы
            check('мини-графики на плитках валют, металлов, крипты', page.locator('#tiles-fx .t-spark path').count() >= 2 and page.locator('#tiles-metal .t-spark path').count() >= 1 and page.locator('#tiles-crypto .t-spark path').count() >= 1)
            page.wait_for_function("document.querySelectorAll('#rows-fuel .t-spark path').length>=1", timeout=8000)
            check('мини-графики на плитках топлива', page.locator('#rows-fuel .t-spark path').count() >= 1)
            check('на главной нет «= 0»', '= 0' not in page.inner_text('#s-home'))
            zero = page.evaluate("chgHTML(10,10,2,false,false,true)")
            check('без изменения — пусто (главная и строка курса), иначе «= 0 %»', 'zero' in zero and '= 0' not in zero and '= 0 %' in page.evaluate("chgHTML(10,10,2)"), zero)
            page.click('#tabs button[data-tab=chart]'); page.click('#segSrc button[data-v=nbu]'); page.click('#segPer button[data-v="365"]')   # НБУ за год — точки по всей ширине
            page.wait_for_function("CH&&CH.id==='usd-nbu'&&+document.querySelector('#chart').dataset.n>50&&document.querySelector('#stats .stat')", timeout=8000); page.wait_for_timeout(300)
            cdp = ctx.new_cdp_session(page)
            bx = page.locator('#chart').bounding_box(); cx, cy = bx['x'] + bx['width'] * 0.5, bx['y'] + bx['height'] * 0.5
            def touch(pts):
                cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': pts[0][0], 'y': pts[0][1]}]})
                for x, y in pts[1:]:
                    cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y}]}); page.wait_for_timeout(16)
                cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); page.wait_for_timeout(250)
            touch([(cx, cy + 10 - i * 12) for i in range(10)])
            check('прокрутка пальцем по графику не выбирает точку', page.locator('#tip').is_hidden())
            page.evaluate("scrollTo(0,0)"); page.wait_for_timeout(200)   # прокрутка могла сдвинуть страницу
            bx = page.locator('#chart').bounding_box(); cy = bx['y'] + bx['height'] * 0.5
            # экранные x первой и последней точки графика (в тестовых данных точки могут стоять кучно)
            xa, xb = page.evaluate("(()=>{const r=document.querySelector('#chart').getBoundingClientRect(),n=CH.pts.length;return [r.left+geo.X(CH.pts[0][0])/geo.W*r.width, r.left+geo.X(CH.pts[n-1][0])/geo.W*r.width];})()")
            touch([(xa + 1, cy)])
            check('касание без сдвига выбирает точку', page.locator('#tip').is_visible())
            t1 = page.text_content('#tip')
            touch([(xa + (xb - xa) * i / 12, cy) for i in range(13)])   # ведение от первой точки к последней
            check('ведение пальцем вдоль графика двигает точку', page.locator('#tip').is_visible() and page.text_content('#tip') != t1, (t1, page.text_content('#tip'), page.locator('#tip').is_visible()))
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— «Оба» (спред), линия НБУ, «С 1 января»')
            data = Data(files)
            ctx = new_ctx(b, data, mobile=True); page = ctx.new_page(); errs = errors_of(page)
            page.add_init_script("if(!localStorage.getItem('kursy-settings'))localStorage.setItem('kursy-settings', JSON.stringify({group:'fx',asset:'usd',src:'cash',side:'sell',per:'30'}))")   # только при первом запуске
            page.goto(APP); wait_tiles(page); page.click('#tabs button[data-tab=chart]'); page.wait_for_timeout(800)
            check('сторона: Покупка / Продажа / Оба', [x.text_content() for x in page.locator('#segSide button').all()] == ['Покупка', 'Продажа', 'Оба'])
            check('плашка «НБУ» у кассы, выключена', page.locator('#nbuBtn').is_visible() and page.get_attribute('#nbuBtn', 'aria-pressed') == 'false' and page.locator('#chNbuLine').is_hidden())
            stl = lambda: [x.get_attribute('data-stat') for x in page.locator('#stats .stat').all()]
            check('«С 1 января» в статистике', 'С 1 января' in stl(), stl())
            page.click('#segSide button[data-v=both]'); page.wait_for_function("document.querySelector('#stats [data-stat=\"Спред\"]')", timeout=5000)
            check('«Оба»: заголовок, две линии, полоса спреда', page.text_content('#chTitle').endswith('и покупка') and page.locator('#chart path[stroke=\"var(--line-buy)\"]').count() == 1 and page.locator('#chart path[fill=\"var(--line)\"]').count() == 1)
            spv = page.text_content('#stats [data-stat="Спред"] .v')
            L = json.loads(files['latest.json']); Lv = {x['id']: x['value'] for x in L['series']}
            exp = (Lv['usd-cash-sell'] - Lv['usd-cash-buy']) / Lv['usd-cash-buy'] * 100
            check('спред = (продажа − покупка) / покупка', spv == fmt(exp, 2) + '\u00a0%' or spv.replace('\u202f', ' ').replace('\u00a0', ' ') == fmt(exp, 2).replace('\u202f', ' ').replace('\u00a0', ' ') + ' %', (spv, exp))
            pos0 = page.evaluate("[document.querySelector('#nbuBtn').getBoundingClientRect().top, document.querySelector('#chVal').getBoundingClientRect().right]")
            page.click('#nbuBtn'); page.wait_for_function("document.querySelector('#stats [data-stat=\"К НБУ\"]')", timeout=5000)
            pos1 = page.evaluate("[document.querySelector('#nbuBtn').getBoundingClientRect().top, document.querySelector('#chVal').getBoundingClientRect().right]")
            check('при включении «НБУ» плашка и курс не сдвигаются', pos0 == pos1, (pos0, pos1))
            check('«НБУ»: пунктир, строка НБУ и «К НБУ»', page.locator('#chart path[stroke-dasharray]').count() == 1 and page.get_attribute('#nbuBtn', 'aria-pressed') == 'true' and page.locator('#chNbuLine').is_visible() and 'НБУ' in page.text_content('#chNbuLine'))
            check('«Оба»: строки «Прод.», «Пок.», «НБУ»', page.locator('#chBuyLine').is_visible() and page.text_content('#chLbl').strip() == 'Прод.' and page.text_content('#chBuyLine .lbl').strip() == 'Пок.' and page.text_content('#chNbuLine .lbl').strip() == 'НБУ')
            rr = page.evaluate("[...document.querySelectorAll('#curBox .cur-line:not([hidden]) .v')].map(e=>Math.round(e.getBoundingClientRect().right))")
            check('курсы в один уровень (правый край чисел)', len(rr) == 3 and len(set(rr)) == 1, rr)
            ov = page.evaluate("(()=>{const b=document.querySelector('#nbuBtn').getBoundingClientRect();return [...document.querySelectorAll('#curBox .cur-line:not([hidden]) > *')].some(e=>{const r=e.getBoundingClientRect();return r.right>b.left+1&&r.left<b.right&&r.bottom>b.top&&r.top<b.bottom;});})()")
            check('плашка «НБУ» не наезжает на строки курса', not ov)
            bx = page.locator('#chart').bounding_box(); page.mouse.move(bx['x'] + bx['width'] * 0.9, bx['y'] + bx['height'] / 2); page.wait_for_timeout(200)
            check('подсказка: покупка и НБУ', 'покупка' in page.text_content('#tip') and 'НБУ' in page.text_content('#tip'), page.text_content('#tip'))
            page.reload(); wait_tiles(page); page.click('#tabs button[data-tab=chart]')
            page.wait_for_function("document.querySelector('#segSide .on')&&document.querySelector('#nbuBtn').getAttribute('aria-pressed')==='true'", timeout=5000)
            check('«Оба» и «НБУ» запоминаются', page.locator('#segSide button.on').text_content() == 'Оба' and page.get_attribute('#nbuBtn', 'aria-pressed') == 'true')
            page.click('#segSrc button[data-v=nbu]'); page.wait_for_timeout(500)
            check('у НБУ нет «Оба» и плашки «НБУ»', page.locator('#segSide').is_hidden() and page.locator('#nbuBtn').is_hidden() and page.locator('#chNbuLine').is_hidden())
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— «Расчёты»: обмен и депозит')
            data = Data(files)
            ctx = new_ctx(b, data, mobile=True); ctx.add_init_script(PUSH_SPY); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page)
            Lv = {x['id']: x['value'] for x in json.loads(files['latest.json'])['series']}
            nv = lambda sel: float(page.input_value(sel).replace('\u202f', '').replace(' ', '').replace(',', '.').replace('−', '-') or 'nan')
            page.click('#tabs button[data-tab=calc]'); page.wait_for_timeout(300)
            check('вкладка «Расчёты»: «Обмен» раскрыт, «Депозит» свёрнут', page.locator('#s-calc').is_visible() and 'is-open' in page.get_attribute('#cc-ex', 'class') and 'is-open' not in page.get_attribute('#cc-dep', 'class'))
            check('источники USD: Карта / Касса / Свой (без НБУ)', [x.text_content() for x in page.locator('#exSrc button').all()] == ['Карта', 'Касса', 'Свой'])
            page.click('#exSrc button[data-v=cash]'); page.click('#exDir button[data-v=sell]')
            page.fill('#exA', '1000'); page.wait_for_timeout(100)
            check('продаю 1000 $ в кассе = 1000 × курс покупки', abs(nv('#exB') - 1000 * Lv['usd-cash-buy']) < 0.01, (page.input_value('#exB'), Lv['usd-cash-buy']))
            page.fill('#exB', '45000'); page.wait_for_timeout(100)
            check('ввод в гривнах → доллары', abs(nv('#exA') - round(45000 / Lv['usd-cash-buy'], 2)) < 0.011, page.input_value('#exA'))
            page.click('#exDir button[data-v=buy]'); page.wait_for_timeout(100)
            check('покупаю — по курсу продажи', abs(nv('#exA') - round(45000 / Lv['usd-cash-sell'], 2)) < 0.011, page.input_value('#exA'))
            check('спред показан (если продажа дороже покупки)', ('Спред' in page.text_content('#exRes')) == (Lv['usd-cash-sell'] > Lv['usd-cash-buy']), (page.text_content('#exRes'), Lv['usd-cash-buy'], Lv['usd-cash-sell']))
            page.click('#exSrc button[data-v=own]'); page.wait_for_timeout(100)
            check('свой курс: по умолчанию — касса', abs(nv('#exOB') - Lv['usd-cash-buy']) < 0.006 and abs(nv('#exOS') - Lv['usd-cash-sell']) < 0.006)
            page.fill('#exOB', '40'); page.fill('#exOS', '41'); page.click('#exDir button[data-v=sell]'); page.fill('#exA', '100'); page.wait_for_timeout(100)
            check('свой курс считается и сравнивается с кассой', abs(nv('#exB') - 4000) < 0.01 and 'касса ПриватБанка' in page.text_content('#exRes'), (page.input_value('#exB'), page.text_content('#exRes')))
            page.select_option('#exCur', 'pln'); page.wait_for_timeout(100)
            check('PLN — только свой курс (НБУ подставлен)', [x.text_content() for x in page.locator('#exSrc button').all()] == ['Свой'] and abs(nv('#exOB') - Lv['pln-nbu']) < 0.006)
            page.select_option('#exCur', 'usd'); page.wait_for_timeout(100)
            check('свой курс USD запомнен', abs(nv('#exOB') - 40) < 0.001)
            page.select_option('#exCur', 'gold'); page.wait_for_timeout(100)
            check('золото: Слиток / Свой, сумма в граммах', [x.text_content() for x in page.locator('#exSrc button').all()] == ['Слиток', 'Свой'] and page.text_content('#exALbl') == 'Сумма, г')
            # депозит
            page.click('#cc-dep .coll-h'); page.wait_for_timeout(100)
            page.fill('#dpA', '100000'); page.fill('#dpT', '12'); page.fill('#dpR', '12,5'); page.wait_for_timeout(300)
            r = 12.5; net = 100000 * r / 100 * (1 - 0.23)
            check('депозит: доход чистыми', fmt(net, 2) in page.text_content('#dpRes'), page.text_content('#dpRes'))
            check('кнопок ставок нет', page.locator('#dpChips').count() == 0)
            page.select_option('#dpCap', 'month'); page.wait_for_timeout(100)
            gross = 100000 * ((1 + r / 1200) ** 12 - 1)
            check('капитализация ежемесячно', fmt(gross, 2) in page.text_content('#dpRes'), page.text_content('#dpRes'))
            check('строка «С учётом инфляции»', 'инфляции' in page.text_content('#dpRes'))
            page.wait_for_timeout(500)
            check('«Если бы положили 1 год назад» по истории', 'год назад' in page.text_content('#dpHist') and 'выгоднее' in page.text_content('#dpHist'), page.text_content('#dpHist'))
            # сравнить с валютой (формулы «Накоплений»)
            page.select_option('#dpCap', 'none'); page.fill('#dpT', '3'); page.fill('#dpR', '15,5'); page.fill('#dpA', '50000')
            page.click('#dpSrc button[data-v=cash]'); page.select_option('#dpMode', 'uah'); page.wait_for_timeout(200)
            B, Sv = Lv['usd-cash-buy'], Lv['usd-cash-sell']; g = 0.155 * 3 / 12 * 0.77
            check('«У меня гривна»: нужен курс покупки = продажа × (1 + доход)', fmt(Sv * (1 + g), 2) in page.text_content('#dpCmp'), page.text_content('#dpCmp'))
            page.fill('#dpF', '50'); page.wait_for_timeout(150)
            check('прогноз: валюта по 50', fmt(50000 / Sv * 50, 0) in page.text_content('#dpCmp'), page.text_content('#dpCmp'))
            page.select_option('#dpMode', 'fx'); page.wait_for_timeout(150)
            check('«У меня валюта»: поле суммы в валюте', page.locator('#dpU').is_visible() and page.text_content('#dpULbl') == 'Сумма, USD' and page.text_content('#dpFLbl') == 'Курс продажи в конце')
            page.fill('#dpU', '1000'); page.fill('#dpF', '46'); page.wait_for_timeout(150)
            back = 1000 * B * (1 + g) / 46
            check('«У меня валюта»: предел курса и выкуп', fmt(B * (1 + g), 2) in page.text_content('#dpCmp') and fmt(back, 2) in page.text_content('#dpCmp'), page.text_content('#dpCmp'))
            fy = page.evaluate("[...document.querySelectorAll('#dpCmpRow .inp,#dpCmpRow .dd')].map(e=>Math.round(e.getBoundingClientRect().top))")
            check('поля в ряду на одном уровне', len(set(fy)) == 1, fy)
            page.reload(); wait_tiles(page); page.click('#tabs button[data-tab=calc]'); page.wait_for_timeout(300)
            check('поля депозита запоминаются', page.input_value('#dpA') == '50000' and page.input_value('#dpCap') == 'none' and page.input_value('#dpMode') == 'fx' and page.input_value('#dpU') == '1000')
            # «Назад»: «Главная» → «Расчёты» → «График» → «Назад» → «Главная»
            page.click('#tabs button[data-tab=chart]'); page.wait_for_timeout(300)
            check('«Расчёты» → «График» без новой записи', page.evaluate('history.state.d') == 1)
            page.go_back(wait_until='commit'); page.wait_for_function("!document.querySelector('#s-home').hidden", timeout=5000)
            check('«Назад» с «Графика» (после «Расчётов») → «Главная»', page.locator('#s-home').is_visible())
            page.click('#tabs button[data-tab=calc]'); page.keyboard.press('Escape'); page.wait_for_function("!document.querySelector('#s-home').hidden", timeout=5000)
            check('Esc с «Расчётов» → «Главная»', page.locator('#s-home').is_visible())
            check('ни одного pushState во время «Назад»', page.evaluate('window.__pushInPop') == 0)
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— ПК: главная по ширине окна')
            for w in (1366, 1920):
                data = Data(files)
                ctx = b.new_context(viewport={'width': w, 'height': 900}, locale='ru-RU', timezone_id='Europe/Kyiv', service_workers='block'); data.attach(ctx)
                page = ctx.new_page(); errs = errors_of(page)
                page.add_init_script("localStorage.setItem('kursy-settings', JSON.stringify({homeOpen:{fx:true,metal:true,crypto:true,fuel:true}}))")
                page.goto(APP); wait_tiles(page); page.wait_for_timeout(500)
                hw = page.evaluate("document.querySelector('#s-home').getBoundingClientRect().width")
                check(f'{w}: главная шире 720 px (до 1600)', 720 < hw <= 1600, hw)
                ov = page.evaluate("[...document.querySelectorAll('#s-home .card')].filter(c=>!c.hidden&&c.scrollWidth>c.clientWidth+1).map(c=>c.id)")
                check(f'{w}: ничего не вылезает за блоки', not ov, ov)
                tw = page.evaluate("Math.min(...[...document.querySelectorAll('#s-home .tile')].map(t=>t.offsetWidth))")
                check(f'{w}: плитки не уже 170 px', tw >= 170, tw)
                top = page.evaluate("[...['#card-fx','#card-metal']].map(s=>Math.round(document.querySelector(s).getBoundingClientRect().top))")
                check(f'{w}: «Валюты» (7 плиток) — во всю строку, «Металлы» ниже', top[1] > top[0])
                page.click('#tabs button[data-tab=chart]'); page.wait_for_timeout(500)
                check(f'{w}: график по центру, не шире 960 px', page.evaluate("document.querySelector('#s-chart').getBoundingClientRect().width") <= 960)
                check('нет ошибок JS', not errs, errs)
                ctx.close()

            print('\n— «Назад» и Esc')
            def sys_back(page):   # системная «Назад»: общая история окна (в лаунчере — вместе с iframe)
                if page.frames[0].url.startswith(LAUNCHER): page.evaluate('history.back()')
                else: page.go_back(wait_until='commit')
            def scr(f):   # какой экран показан
                return f.evaluate("['home','chart','svc'].find(k=>!document.querySelector('#s-'+k).hidden)")
            def wait_scr(f, k):
                f.wait_for_function(f"!document.querySelector('#s-{k}').hidden", timeout=5000)
                return scr(f) == k
            def back_ok(page, f, k):
                sys_back(page); page.wait_for_timeout(250)
                try: return wait_scr(f, k)
                except Exception: return False
            data = Data(files)
            ctx = new_ctx(b, data, mobile=True); ctx.add_init_script(PUSH_SPY); page = ctx.new_page(); errs = errors_of(page)
            page.goto(APP); wait_tiles(page)
            check('запуск на «Главной», одна запись приложения', scr(page) == 'home' and page.evaluate("history.state&&history.state.kv") == 'home')
            page.click('#tabs button[data-tab=chart]'); page.click('#gearBtn'); wait_scr(page, 'svc')
            check('«Главная» → «График» → ⚙: настройки', scr(page) == 'svc')
            check('«Назад» из настроек → «График»', back_ok(page, page, 'chart'))
            check('«Назад» с «Графика» → «Главная»', back_ok(page, page, 'home'))
            page.go_back(wait_until='commit'); page.wait_for_timeout(400)
            check('«Назад» с «Главной» → выход из приложения', page.url == 'about:blank', page.url)
            page.goto(APP); wait_tiles(page)
            page.click('#gearBtn'); wait_scr(page, 'svc')
            check('⚙ с «Главной» → «Назад» → «Главная»', back_ok(page, page, 'home'))
            L0 = page.evaluate('history.length')
            for _ in range(3):
                page.click('#tabs button[data-tab=chart]'); wait_scr(page, 'chart')
                page.click('#tabs button[data-tab=home]'); wait_scr(page, 'home')
            check('вкладки туда-обратно — записи не копятся', page.evaluate('history.length') == L0, (L0, page.evaluate('history.length')))
            page.locator('#tiles .tile[data-asset="eur"]').click(); wait_scr(page, 'chart')
            check('плитка → «График» → «Назад» → «Главная»', back_ok(page, page, 'home'))
            page.click('#gearBtn'); wait_scr(page, 'svc'); page.click('#tabs button[data-tab=chart]'); wait_scr(page, 'chart')
            check('⚙ с «Главной» → вкладка «График» → «Назад» → «Главная»', back_ok(page, page, 'home'))
            page.click('#tabs button[data-tab=chart]'); page.click('#gearBtn'); wait_scr(page, 'svc')
            page.click('#tabs button[data-tab=home]'); page.wait_for_timeout(300)
            check('из настроек нажатием «Главная» — на «Главную», без лишних записей', wait_scr(page, 'home') and page.evaluate('history.state.d') == 0)
            page.click('#gearBtn'); wait_scr(page, 'svc'); page.click('#gearBtn')
            check('повторная ⚙ снимает запись настроек', wait_scr(page, 'home') and page.evaluate('history.state.d') == 0)
            # Esc
            page.click('#tabs button[data-tab=chart]'); page.click('#gearBtn'); wait_scr(page, 'svc')
            page.keyboard.press('Escape'); check('Esc из настроек → «График»', wait_scr(page, 'chart'))
            page.keyboard.press('Escape'); check('Esc с «Графика» → «Главная»', wait_scr(page, 'home'))
            page.evaluate("addEventListener('keydown',e=>{if(e.key==='Escape')window.__escPrev=e.defaultPrevented})")
            page.keyboard.press('Escape'); page.wait_for_timeout(300)
            check('Esc на «Главной» не перехватывается', scr(page) == 'home' and page.evaluate('window.__escPrev') is False)
            check('ни одного pushState во время обработки «Назад»', page.evaluate('window.__pushInPop') == 0, page.evaluate('window.__pushInPop'))
            check('нет ошибок JS', not errs, errs)
            ctx.close()

            print('\n— В лаунчере (iframe)')
            data = Data(files)
            ctx = new_ctx(b, data, mobile=True); ctx.add_init_script(PUSH_SPY); page = ctx.new_page(); errs = errors_of(page)
            page.goto(LAUNCHER); page.click('#tile')
            fr = page.frame_locator('#fr')
            fr.locator('#tiles .tile[data-asset="usdt"]').wait_for(state='attached', timeout=10000)
            fr.locator('#tiles .tile[data-asset="eur"]').click()
            check('в iframe работает график', fr.locator('#s-chart').is_visible())
            ff = page.frame(name=None, url=lambda u: 'index.html' in u)
            fr.locator('#gearBtn').click(); wait_scr(ff, 'svc')
            check('лаунчер: «Назад» из настроек → «График»', back_ok(page, ff, 'chart'))
            check('лаунчер: «Назад» с «Графика» → «Главная»', back_ok(page, ff, 'home'))
            sys_back(page); page.wait_for_timeout(400)
            check('лаунчер: «Назад» с «Главной» → плитки лаунчера', page.locator('#tiles').is_visible() and page.locator('#fr').count() == 0)
            page.click('#tile'); fr.locator('#tiles .tile[data-asset="usdt"]').wait_for(state='attached', timeout=10000)
            ff = page.frame(name=None, url=lambda u: 'index.html' in u)
            fr.locator('#tabs button[data-tab=chart]').click(); fr.locator('#gearBtn').click(); wait_scr(ff, 'svc')
            page.keyboard.press('Escape'); check('лаунчер: Esc из настроек → «График»', wait_scr(ff, 'chart'))
            page.keyboard.press('Escape'); check('лаунчер: Esc с «Графика» → «Главная»', wait_scr(ff, 'home'))
            check('лаунчер: приложение не закрылось раньше времени', page.locator('#fr').count() == 1)
            check('лаунчер: ни одного pushState во время «Назад»', ff.evaluate('window.__pushInPop') == 0)
            check('нет ошибок JS', not errs, errs)
            ctx.close()
            b.close()

        print('\n— Файлы')
        src = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        sw = open(os.path.join(ROOT, 'sw.js'), encoding='utf-8').read()
        av = re.search(r"APP_VERSION='([\d.]+)'", src).group(1)
        ad = re.search(r"APP_DATE='([\d.]+)'", src).group(1)
        swv = re.search(r"const VERSION='([\d.]+)'", sw).group(1)
        check('VERSION в sw.js = APP_VERSION', av == swv, (av, swv))
        rm = open(os.path.join(ROOT, 'ROADMAP.md'), encoding='utf-8').read()
        check('ROADMAP обновлён под версию', f'Обновлено: {ad} · версия {av}' in rm)
        lic = open(os.path.join(ROOT, 'LICENSE'), encoding='utf-8').read()
        check('LICENSE RU+EN', 'Все права защищены' in lic and 'All rights reserved' in lic)
        check('sw удаляет только свои кэши', "k.startsWith('kursy-')" in sw and 'skipWaiting()' in sw and "e.data === 'SKIP_WAITING'" in sw)
    finally:
        if srv: srv.terminate()
    return all(results)

if __name__ == '__main__':
    ok = main()
    print('\nИТОГ:', f'всё прошло ({len(results)})' if ok else f'есть ошибки: {results.count(False)} из {len(results)}')
    sys.exit(0 if ok else 1)
