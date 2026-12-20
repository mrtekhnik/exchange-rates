"""Имитация данных бота «Мониторинг» (репозиторий mrtekhnik/rates) для автотестов.
Формат — как у настоящих файлов: latest.json, hourly/ДАТА.json (30 дней), daily/ГОД.json (open, high, low, close).
История — как в настоящем репозитории: daily/ с 2015 года, у каждого ряда своё начало
(НБУ — 2015, касса — 2020, крипта — 30.12.2024, карта — только с «сегодня»)."""
import json, math
from datetime import datetime, timedelta, timezone, date

KYIV = timezone(timedelta(hours=2))   # зимой Киев = UTC+2 (тесты гоняются в декабре; для формата это неважно)
FIRST_YEAR = 2015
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
    files['latest.json'] = {'version': 1, 'updated': upd.replace(minute=10).isoformat(), 'series': latest}
    for day, ser in hourly.items():
        files[f'hourly/{day}.json'] = {'version': 1, 'date': day,
            'series': [{**meta(s), 'points': ser[s[0]]} for s in SERIES if s[0] in ser]}
    for y, ser in daily.items():
        if y in skip_years:
            continue
        files[f'daily/{y}.json'] = {'version': 1, 'year': y,
            'series': [{**meta(s), 'points': ser[s[0]]} for s in SERIES if s[0] in ser]}
    return {k: json.dumps(v, ensure_ascii=False) for k, v in files.items()}
