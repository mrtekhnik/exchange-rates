"""Имитация данных бота «Мониторинг» (репозиторий mrtekhnik/rates) для автотестов.
Формат — как у настоящих файлов: latest.json, hourly/ДАТА.json (30 дней), daily/ГОД.json (open, high, low, close).
История — как в настоящем репозитории: daily/ с 2015 года, у каждого ряда своё начало
(НБУ — 2015, касса — 2020, крипта — 30.12.2024, карта — только с «сегодня»)."""
import json, math
from datetime import datetime, timedelta, timezone, date

KYIV = timezone(timedelta(hours=2))   # зимой Киев = UTC+2 (тесты гоняются в декабре; для формата это неважно)
FIRST_YEAR = 2009
SERIES = [  # id, title, unit, source, base, start
    ('usd-card-buy', 'USD по карте, покупка', 'грн', 'Monobank', 45.02, 'today'),
    ('usd-card-sell', 'USD по карте, продажа', 'грн', 'Monobank', 45.44, 'today'),
    ('eur-card-buy', 'EUR по карте, покупка', 'грн', 'Monobank', 48.17, 'today'),
    ('eur-card-sell', 'EUR по карте, продажа', 'грн', 'Monobank', 48.77, 'today'),
    ('usd-cash-buy', 'USD в кассе, покупка', 'грн', 'ПриватБанк', 44.85, '2020-01-01'),
    ('usd-cash-sell', 'USD в кассе, продажа', 'грн', 'ПриватБанк', 45.45, '2020-01-01'),
    ('eur-cash-buy', 'EUR в кассе, покупка', 'грн', 'ПриватБанк', 47.9, '2020-01-01'),
    ('eur-cash-sell', 'EUR в кассе, продажа', 'грн', 'ПриватБанк', 48.9, '2020-01-01'),
    ('usd-nbu', 'USD, НБУ', 'грн', 'НБУ', 45.22, '2015-01-01'),
    ('eur-nbu', 'EUR, НБУ', 'грн', 'НБУ', 48.46, '2015-01-01'),
    ('gold-nbu', 'Золото, НБУ', 'грн/г', 'НБУ', 5315.04, '2015-01-01'),
    ('silver-nbu', 'Серебро, НБУ', 'грн/г', 'НБУ', 61.94, '2015-01-01'),
    ('btc-buy', 'Bitcoin, покупка', 'USD', 'биржа', 46781.7, '2024-12-30'),
    ('btc-sell', 'Bitcoin, продажа', 'USD', 'биржа', 46781.8, '2024-12-30'),
    ('eth-buy', 'Ethereum, покупка', 'USD', 'биржа', 1545.42, '2024-12-30'),
    ('eth-sell', 'Ethereum, продажа', 'USD', 'биржа', 1545.43, '2024-12-30'),
    ('usdt-buy', 'Tether (USDT), покупка', 'USD', 'биржа', 0.99918, '2024-12-30'),
    ('usdt-sell', 'Tether (USDT), продажа', 'USD', 'биржа', 0.99919, '2024-12-30'),
    ('gold-bank-buy', 'Золото, слиток 10 г, банк покупает', 'грн/г', 'ПриватБанк-металлы', 5050.0, 'today'),
    ('gold-bank-sell', 'Золото, слиток 10 г, банк продаёт', 'грн/г', 'ПриватБанк-металлы', 5650.0, 'today'),
    ('silver-bank-buy', 'Серебро, слиток 10 г, банк покупает', 'грн/г', 'ПриватБанк-металлы', 48.5, 'today'),
    ('silver-bank-sell', 'Серебро, слиток 10 г, банк продаёт', 'грн/г', 'ПриватБанк-металлы', 75.3, 'today'),
]

# новые ряды (только daily/): id, title, unit, source, base, start, kind
ECON = [
    ('pln-nbu', 'PLN, НБУ', 'грн', 'НБУ', 10.9, '2015-01-01', 'nbu'),
    ('gbp-nbu', 'GBP, НБУ', 'грн', 'НБУ', 57.7, '2015-01-01', 'nbu'),
    ('chf-nbu', 'CHF, НБУ', 'грн', 'НБУ', 52.2, '2015-01-01', 'nbu'),
    ('cny-nbu', 'CNY, НБУ', 'грн', 'НБУ', 6.73, '2015-01-01', 'nbu'),
    ('fuel-a95p', 'Бензин А-95+', 'грн/л', 'Минфин', 80.9, '2015-06-23', 'work'),
    ('fuel-a95', 'Бензин А-95', 'грн/л', 'Минфин', 77.26, '2015-06-23', 'work'),
    ('fuel-a92', 'Бензин А-92', 'грн/л', 'Минфин', 73.79, '2015-06-23', 'work'),
    ('fuel-dp', 'Дизельное топливо', 'грн/л', 'Минфин', 89.51, '2015-06-23', 'work'),
    ('fuel-gas', 'Автогаз', 'грн/л', 'Минфин', 57.2, '2015-06-23', 'work'),
    ('key-rate', 'Учётная ставка НБУ', '%', 'НБУ', 16.5, '2015-01-01', 'step'),
    ('ovdp-1y', 'ОВДП в грн, около года', '%', 'НБУ', 14.5, '2020-01-14', 'sparse'),
    ('cpi-yoy', 'Инфляция за год', '%', 'НБУ', 12.0, '2009-12-01', 'month'),
    ('cpi-mom', 'Инфляция за месяц', '%', 'НБУ', 1.3, '2009-12-01', 'month'),
    ('dep-uah', 'Депозиты до года, грн', '% годовых', 'НБУ', 12.34, '2016-07-01', 'month'),
    ('dep-fx', 'Депозиты до года, валюта', '% годовых', 'НБУ', 0.96, '2016-07-01', 'month'),
]

def val(base, h, k):
    """Плавная предсказуемая кривая: h — часы от 2015-01-01, k — номер серии."""
    return round(base * (1 + 0.03 * math.sin(h / 300 + k) + 0.004 * math.sin(h / 7 + k)), 5)

H0 = datetime(FIRST_YEAR, 1, 1, tzinfo=KYIV)
hours_of = lambda t: int((t - H0).total_seconds() // 3600)

def build(now=None, updated_shift_h=0, skip_years=()):
    """skip_years — годы, файла которых «нет» (404)."""
    now = (now or datetime.now(KYIV)).astimezone(KYIV).replace(minute=0, second=0, microsecond=0)
    upd = now - timedelta(hours=updated_shift_h)
    today = upd.date()
    meta = lambda s: {'id': s[0], 'title': s[1], 'unit': s[2], 'source': s[3]}
    files, latest, hourly = {}, [], {}
    daily = {}   # year -> sid -> [points]
    for k, s in enumerate(SERIES):
        sid, base, start = s[0], s[4], s[5]
        start = today if start == 'today' else date.fromisoformat(start)
        nbu = sid.endswith('-nbu')
        if nbu:   # НБУ — раз в день, курс на завтра
            d, last = start, None
            while d <= today + timedelta(days=1):
                v = val(base, hours_of(datetime(d.year, d.month, d.day, 12, tzinfo=KYIV)), k)
                daily.setdefault(d.year, {}).setdefault(sid, []).append([d.isoformat(), v, v, v, v]); last = (d, v)
                d += timedelta(days=1)
            latest.append({**meta(s), 'time': last[0].isoformat(), 'value': last[1]})
            continue
        # дни до последних 30 — только дневные; последние 30 дней — по часам (и дневные из них)
        hstart = max(datetime(start.year, start.month, start.day, tzinfo=KYIV), upd - timedelta(days=30))
        d = start
        while d < hstart.date():
            vals = [val(base, hours_of(datetime(d.year, d.month, d.day, h, tzinfo=KYIV)), k) for h in (0, 8, 16, 23)]
            daily.setdefault(d.year, {}).setdefault(sid, []).append([d.isoformat(), vals[0], max(vals), min(vals), vals[-1]])
            d += timedelta(days=1)
        t, day_vals = hstart, {}
        while t <= upd:
            v = val(base, hours_of(t), k)
            hourly.setdefault(t.date().isoformat(), {}).setdefault(sid, []).append([t.isoformat(), v])
            day_vals.setdefault(t.date(), []).append(v)
            last = (t, v); t += timedelta(hours=1)
        for dd, vals in sorted(day_vals.items()):
            daily.setdefault(dd.year, {}).setdefault(sid, []).append([dd.isoformat(), vals[0], max(vals), min(vals), vals[-1]])
        latest.append({**meta(s), 'time': last[0].isoformat(), 'value': last[1]})
    # новые ряды: только daily/ и latest.json
    for k, s in enumerate(ECON):
        sid, base, start, kind = s[0], s[4], date.fromisoformat(s[5]), s[6]
        end = today + timedelta(days=1) if kind == 'nbu' else today - timedelta(days=1)
        if kind == 'month':   # точка на 1-е число месяца, данные за прошлый месяц
            end = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            if sid.startswith('dep'):
                end = (end - timedelta(days=1)).replace(day=1)
        d, last, i = start, None, 0
        while d <= end:
            ok = kind in ('nbu', 'step') or (kind == 'work' and d.weekday() < 5) or (kind == 'sparse' and d.weekday() == 1 and (d.toordinal() // 7) % 2 == 0) or kind == 'month'
            if ok:
                h = hours_of(datetime(d.year, d.month, d.day, 12, tzinfo=KYIV))
                v = round(base + 2 * math.sin(h / 900 + k), 1 if kind == 'month' else 2) if kind != 'step' else (16.5 if d >= today - timedelta(days=54) else 16.0)
                daily.setdefault(d.year, {}).setdefault(sid, []).append([d.isoformat(), v, v, v, v]); last = (d, v)
            if kind == 'month':
                d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
            else:
                d += timedelta(days=1)
        latest.append({'id': sid, 'title': s[1], 'unit': s[2], 'source': s[3], 'time': last[0].isoformat(), 'value': last[1]})
    files['latest.json'] = {'version': 1, 'updated': upd.replace(minute=10).isoformat(), 'series': latest}
    for day, ser in hourly.items():
        files[f'hourly/{day}.json'] = {'version': 1, 'date': day,
            'series': [{**meta(s), 'points': ser[s[0]]} for s in SERIES if s[0] in ser]}
    for y, ser in daily.items():
        if y in skip_years:
            continue
        files[f'daily/{y}.json'] = {'version': 1, 'year': y,
            'series': [{**meta(s), 'points': ser[s[0]]} for s in SERIES + ECON if s[0] in ser]}
    return {k: json.dumps(v, ensure_ascii=False) for k, v in files.items()}
