"""Имитация данных бота «Мониторинг» (репозиторий mrtekhnik/rates) для автотестов.
Формат — как у настоящих файлов: latest.json, hourly/ДАТА.json (30 дней), daily/ГОД.json (open, high, low, close)."""
import json, math
from datetime import datetime, timedelta, timezone

KYIV = timezone(timedelta(hours=2))   # зимой Киев = UTC+2 (тесты гоняются в декабре; для формата это неважно)
SERIES = [  # id, title, unit, source, base
    ('usd-card-buy', 'USD по карте, покупка', 'грн', 'Monobank', 45.02),
    ('usd-card-sell', 'USD по карте, продажа', 'грн', 'Monobank', 45.44),
    ('eur-card-buy', 'EUR по карте, покупка', 'грн', 'Monobank', 48.17),
    ('eur-card-sell', 'EUR по карте, продажа', 'грн', 'Monobank', 48.77),
    ('usd-cash-buy', 'USD в кассе, покупка', 'грн', 'ПриватБанк', 44.85),
    ('usd-cash-sell', 'USD в кассе, продажа', 'грн', 'ПриватБанк', 45.45),
    ('eur-cash-buy', 'EUR в кассе, покупка', 'грн', 'ПриватБанк', 47.9),
    ('eur-cash-sell', 'EUR в кассе, продажа', 'грн', 'ПриватБанк', 48.9),
    ('usd-nbu', 'USD, НБУ', 'грн', 'НБУ', 45.22),
    ('eur-nbu', 'EUR, НБУ', 'грн', 'НБУ', 48.46),
    ('gold-nbu', 'Золото, НБУ', 'грн/г', 'НБУ', 5315.04),
    ('silver-nbu', 'Серебро, НБУ', 'грн/г', 'НБУ', 61.94),
    ('btc-buy', 'Bitcoin, покупка', 'USD', 'биржа', 46781.7),
    ('btc-sell', 'Bitcoin, продажа', 'USD', 'биржа', 46781.8),
    ('eth-buy', 'Ethereum, покупка', 'USD', 'биржа', 1545.42),
    ('eth-sell', 'Ethereum, продажа', 'USD', 'биржа', 1545.43),
    ('usdt-buy', 'Tether (USDT), покупка', 'USD', 'биржа', 0.99918),
    ('usdt-sell', 'Tether (USDT), продажа', 'USD', 'биржа', 0.99919),
]

def val(base, h, k):
    """Плавная предсказуемая кривая: h — часы от начала года, k — номер серии."""
    return round(base * (1 + 0.03 * math.sin(h / 300 + k) + 0.004 * math.sin(h / 7 + k)), 5)

def build(now=None, updated_shift_h=0):
    now = (now or datetime.now(KYIV)).astimezone(KYIV).replace(minute=6, second=0, microsecond=0)
    upd = now - timedelta(hours=updated_shift_h)
    y0 = datetime(now.year, 1, 1, tzinfo=KYIV)
    files, hourly, daily = {}, {}, {}
    hours = int((upd - y0).total_seconds() // 3600)
    for k, (sid, title, unit, src, base) in enumerate(SERIES):
        nbu = sid.endswith('-nbu')
        for h in range(hours + 1):
            t = y0 + timedelta(hours=h)
            if nbu and t.hour != 12:
                continue
            v = val(base, h, k)
            day = (t + timedelta(days=1)).date().isoformat() if nbu else t.date().isoformat()  # НБУ — курс на завтра
            d = daily.setdefault(sid, {}).setdefault(day, [])
            d.append(v)
            if not nbu and (upd - t) <= timedelta(days=30):
                hourly.setdefault(t.date().isoformat(), {}).setdefault(sid, []).append([t.isoformat(), v])
    meta = lambda sid: dict(zip(('id', 'title', 'unit', 'source'), next(s for s in SERIES if s[0] == sid)[:4]))
    latest = []
    for sid, *_ in SERIES:
        days = daily[sid]
        if sid.endswith('-nbu'):
            last = max(days); latest.append({**meta(sid), 'time': last, 'value': days[last][-1]})
        else:
            today = max(hourly); p = hourly[today][sid][-1]
            latest.append({**meta(sid), 'time': p[0], 'value': p[1]})
    files['latest.json'] = {'version': 1, 'updated': upd.replace(minute=10).isoformat(), 'series': latest}
    for day, ser in hourly.items():
        files[f'hourly/{day}.json'] = {'version': 1, 'date': day,
            'series': [{**meta(sid), 'points': ser[sid]} for sid, *_ in SERIES if sid in ser]}
    files[f'daily/{now.year}.json'] = {'version': 1, 'year': now.year, 'series': [
        {**meta(sid), 'points': [[d, v[0], max(v), min(v), v[-1]] for d, v in sorted(daily[sid].items()) if d.startswith(str(now.year))]}
        for sid, *_ in SERIES]}
    return {k: json.dumps(v, ensure_ascii=False) for k, v in files.items()}
