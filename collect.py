from html.parser import HTMLParser
from urllib.request import urlopen, Request
from urllib.parse import urljoin, urlparse
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
import re
import json
import time
import unicodedata

BASE = 'https://sayostay.dspm.jp/'
ROOT = Path(__file__).resolve().parent
ARTIST = 'さよならステイチューン'
TODAY = datetime.now(timezone(timedelta(hours=9))).date()

NEWS = BASE + 'contents/menu/18582'
SCHEDULE = BASE + 'schedules/menu/18610'
TOUR = BASE + 'contents/478992'

def normalize(s):
    return unicodedata.normalize('NFKC', s).strip()

class Page(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.links = []
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        if tag == 'a':
            href = dict(attrs).get('href', '')
            self.links.append(urljoin(self.url, href))

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())

def fetch(url):
    print('Checking:', url)
    req = Request(url, headers={
        'User-Agent': 'PersonalLiveCalendar/2.0'
    })
    with urlopen(req, timeout=30) as response:
        p = Page(url)
        p.feed(response.read().decode('utf-8', errors='replace'))
    time.sleep(2)
    return p

def safe_fetch(url):
    try:
        return fetch(url)
    except Exception as e:
        print('Skipped:', url, str(e))
        return None

def links_from(pages, kind):
    result = []

    for page in pages:
        if page is None:
            continue

        for url in page.links:
            p = urlparse(url)

            if p.hostname != 'sayostay.dspm.jp':
                continue

            if re.fullmatch(r'/' + kind + r'/\d+/?', p.path):
                clean = BASE.rstrip('/') + p.path.rstrip('/')
                result.append(clean)

    return list(dict.fromkeys(result))

def make_event(day, title, venue, times, url):
    return {
        'artist': ARTIST,
        'date': day.isoformat(),
        'title': title,
        'venue': venue,
        'time': times,
        'url': url
    }

def get_times(text):
    m = re.search(
        r'OPEN\s*\d{1,2}:\d{2}\s*/\s*START\s*\d{1,2}:\d{2}',
        text,
        re.I
    )
    return m.group(0) if m else ''

def get_schedule(url):
    page = safe_fetch(url)

    if not page:
        return []

    parts = page.parts

    idx = next(
        (i for i, p in enumerate(parts)
         if p == 'SCHEDULE'
         and i + 1 < len(parts)
         and re.match(r'20\d{2}[/.年-]', parts[i+1])),
        None
    )

    if idx is None:
        return []

    section = parts[idx+1:]
    content = normalize('\n'.join(section))

    d = re.search(
        r'(20\d{2})[/.年-](\d{1,2})[/.月-](\d{1,2})',
        content
    )

    if not d:
        return []

    try:
        day = date(*map(int, d.groups()))
    except ValueError:
        return []

    title = parts[idx-1] if idx else '公演名未取得'
    venue = section[1] if len(section) > 1 else '会場未取得'

    return [
        make_event(day, title, venue, get_times(content), url)
    ]

def get_news(url):
    page = safe_fetch(url)

    if not page:
        return []

    parts = page.parts
    text = normalize('\n'.join(parts))

    idx = next(
        (i for i, p in enumerate(parts)
         if p == 'NEWS'
         and i > 0
         and re.search(
             r'ツアー|ライブ|公演|生誕|出演|対バン|LIVE|TOUR',
             parts[i-1],
             re.I
         )),
        None
    )

    if idx is None:
        if url == TOUR:
            title = ARTIST + ' 東名阪ツアー TUNE UP♡TRAVEL'
        else:
            return []
    else:
        title = parts[idx-1]

    pub = re.search(
        r'(20\d{2})[/.年-](\d{1,2})[/.月-](\d{1,2})\s+\d{1,2}:\d{2}',
        text
    )

    published = None

    if pub:
        try:
            published = date(*map(int, pub.groups()))
        except ValueError:
            pass

    if published is None and url == TOUR:
        published = date(2026, 12, 10)

    section = re.search(
        r'[■●◆]?\s*(?:開催日程|公演日程|日程)\s*[:：]?\s*\n(.*)',
        text,
        re.S
    )

    if not section:
        return []

    body = re.split(
        r'\n\s*(?:[■●◆]|チケット|料金|抽選|受付|入金|販売)',
        section.group(1),
        maxsplit=1
    )[0]

    result = []

    for line in body.splitlines():
        m = re.match(
            r'^\s*(?:(20\d{2})[年/.-])?'
            r'(\d{1,2})[月/.-](\d{1,2})日?'
            r'\s*\(([月火水木金土日])(?:祝)?\)\s*(.+)$',
            line
        )

        if not m:
            continue

        year, month, day, weekday, venue = m.groups()
        month = int(month)
        day = int(day)

        if year:
            year = int(year)
        elif published:
            year = published.year
            if month < published.month:
                year += 1
        else:
            continue

        try:
            event_day = date(year, month, day)
        except ValueError:
            continue

        if '月火水木金土日'[event_day.weekday()] != weekday:
            continue

        if event_day < TODAY - timedelta(days=7):
            continue

        if re.search(r'申込|販売|抽選|入金|受付', venue):
            continue

        result.append(
            make_event(
                event_day,
                title,
                venue.strip(),
                '',
                url + '#live-' + event_day.isoformat()
            )
        )

    return result

def known_events():
    result = []

    result.append(make_event(
        date(2027, 1, 10),
        '雨模様のソラリス 対バン TOUR 雨奇晴好',
        '大阪 Live House Pangea',
        'OPEN 11:30 / START 12:00',
        'https://perfectmusic.zaiko.io/ja/e/solaris-tour-2027'
    ))

    tour_dates = [
        (2, 27, '東京・新宿MARZ'),
        (3, 6, '大阪・難波mele'),
        (3, 13, '名古屋・Ell.Size'),
        (3, 28, '東京・代官山UNIT')
    ]

    for month, day, venue in tour_dates:
        d = date(2027, month, day)

        result.append(make_event(
            d,
            ARTIST + ' 東名阪ツアー TUNE UP♡TRAVEL',
            venue,
            '',
            TOUR + '#live-' + d.isoformat()
        ))

    return result

def clean(s):
    return re.sub(
        r'[\W_]+',
        '',
        normalize(s).lower()
    )

def same_event(a, b):
    if a['date'] != b['date']:
        return False

    ta = clean(a['title'])
    tb = clean(b['title'])
    va = clean(a['venue'])
    vb = clean(b['venue'])

    title_match = (
        ta == tb
        or (min(len(ta), len(tb)) >= 8
            and (ta in tb or tb in ta))
        or SequenceMatcher(None, ta, tb).ratio() >= 0.7
    )

    venue_match = (
        va and vb
        and (va in vb or vb in va)
    )

    return title_match and venue_match

def add_event(events, event):
    key = event['url']

    if key in events:
        events[key] = event
        return

    for old_key, old in list(events.items()):
        if same_event(old, event):
            event['url'] = old_key

            if not event['time']:
                event['time'] = old.get('time', '')

            events[old_key] = event
            return

    events[key] = event

def main():
    old_file = ROOT / 'events.json'

    old = (
        json.loads(old_file.read_text(encoding='utf-8'))
        if old_file.exists() else []
    )

    events = {e['url']: e for e in old}

    home = fetch(BASE)
    calendar = safe_fetch(SCHEDULE)
    news = safe_fetch(NEWS)

    pages = [home, calendar, news]

    schedule_urls = links_from(pages, 'schedules')
    news_urls = links_from([home, news], 'contents')

    if TOUR not in news_urls:
        news_urls.insert(0, TOUR)

    found = 0

    for event in known_events():
        if event['date'] >= TODAY.isoformat():
            if event['url'] not in events:
                add_event(events, event)

    for url in schedule_urls[:40]:
        for event in get_schedule(url):
            add_event(events, event)
            found += 1

    for url in news_urls[:15]:
        for event in get_news(url):
            add_event(events, event)
            found += 1

    result = sorted(
        events.values(),
        key=lambda e: e['date']
    )

    if not result:
        raise RuntimeError('No events collected')

    data = json.dumps(
        result,
        ensure_ascii=False,
        indent=2
    )

    (ROOT / 'events.json').write_text(
        data,
        encoding='utf-8'
    )

    (ROOT / 'events.js').write_text(
        'window.LIVE_EVENTS = ' + data + ';\n',
        encoding='utf-8'
    )

    print('Newly scanned events:', found)
    print('Total events:', len(result))

_original_links_from = links_from

def links_from(pages, kind):
    result = _original_links_from(pages, kind)

    if kind != 'schedules':
        return result

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            try:
                page = browser.new_page(
                    locale='ja-JP',
                    timezone_id='Asia/Tokyo'
                )

                page.goto(
                    SCHEDULE,
                    wait_until='domcontentloaded',
                    timeout=60000
                )

                page.wait_for_selector(
                    'a[href*="/schedules/"]:not([href*="/menu/"])',
                    state='attached',
                    timeout=20000
                )

                for month_offset in range(6):
                    page.wait_for_timeout(3000)

                    rendered = Page(page.url)
                    rendered.feed(page.content())

                    result.extend(
                        _original_links_from(
                            [rendered], kind
                        )
                    )

                    print("Month scanned:", month_offset + 1)

                    if month_offset < 5:
                        page.locator("button.fc-next-button").click()

            finally:
                browser.close()

    except Exception as e:
        print('Browser collection failed:', str(e))

    result = list(dict.fromkeys(result))
    print('Schedule URLs:', len(result))
    return result


if __name__ == '__main__':
    main()
