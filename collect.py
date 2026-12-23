from html.parser import HTMLParser
from urllib.request import urlopen, Request
from urllib.parse import urljoin, urlparse
from pathlib import Path
from datetime import date
import re
import json
import time

BASE = 'https://sayostay.dspm.jp/'
ROOT = Path(__file__).resolve().parent

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        if tag == 'a':
            href = dict(attrs).get('href', '')
            url = urljoin(BASE, href)
            p = urlparse(url)
            if p.hostname == 'sayostay.dspm.jp' and re.fullmatch(r'/schedules/\d+/?', p.path):
                self.links.append(BASE.rstrip('/') + p.path.rstrip('/'))

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())

def fetch(url):
    req = Request(url, headers={
        'User-Agent': 'PersonalLiveCalendar/1.0'
    })
    with urlopen(req, timeout=30) as response:
        page = Page()
        page.feed(response.read().decode('utf-8', errors='replace'))
        return page

def main():
    home = fetch(BASE)
    urls = list(dict.fromkeys(home.links))

    if not urls:
        raise RuntimeError('No schedule links found')

    old_file = ROOT / 'events.json'
    old = json.loads(old_file.read_text(encoding='utf-8')) if old_file.exists() else []
    events = {e['url']: e for e in old}
    found = 0

    for url in urls:
        try:
            page = fetch(url)
            parts = page.parts

            idx = next(
                (i for i, p in enumerate(parts)
                 if p == 'SCHEDULE'
                 and i + 1 < len(parts)
                 and re.match(r'20\d{2}[/.年-]', parts[i+1])),
                None
            )

            if idx is None:
                raise ValueError('Schedule section not found')

            section = parts[idx+1:]
            content = '\n'.join(section)
            d = re.search(r'(20\d{2})[/.年-](\d{1,2})[/.月-](\d{1,2})', content)

            if not d:
                raise ValueError('Date not found')

            day = date(*map(int, d.groups())).isoformat()
            title = parts[idx-1] if idx else '公演名未取得'
            venue = section[1] if len(section) > 1 else '会場未取得'

            times = re.search(
                r'OPEN\s*\d{1,2}:\d{2}\s*/\s*START\s*\d{1,2}:\d{2}',
                content,
                re.I
            )

            events[url] = {
                'artist': 'さよならステイチューン',
                'title': title,
                'date': day,
                'venue': venue,
                'time': times.group(0) if times else '',
                'url': url
            }

            found += 1
            print('Collected:', day, title)

        except Exception as e:
            print('Skipped:', url, str(e))

        time.sleep(2)

    if not found:
        raise RuntimeError('No events collected')

    result = sorted(events.values(), key=lambda e: e['date'])
    data = json.dumps(result, ensure_ascii=False, indent=2)

    (ROOT / 'events.json').write_text(data, encoding='utf-8')
    (ROOT / 'events.js').write_text(
        'window.LIVE_EVENTS = ' + data + ';\n',
        encoding='utf-8'
    )

    print('Total events:', len(result))

if __name__ == '__main__':
    main()
