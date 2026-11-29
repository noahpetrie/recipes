"""
home fork: read a store receipt (PDF or pasted text) into one row per item.

  read_pdf(file)          the text of a PDF receipt (Costco's "In-Warehouse Receipt" download is a text PDF)
  parse(text)             {'store', 'date', 'items': [{line, item_no, name, price, taxable, discount}]}
                          Costco lines look like "367154 TUNA IN OIL 13.29 N"; an instant-savings line
                          "402586 / 55503 5.00-" is subtracted from item 55503. Other receipts fall back
                          to one item per line (the old paste matcher in cookbook/views/home_groceries.py).
  costco_product(no)      the product behind a Costco item number, from its public product page:
                          costco.ca/p/-/x/<no>, then costcobusinesscentre.ca/p/-/x/<no> (warehouse-only
                          items are often listed there). {name, image, url, source} or None. Cached.
  pack(name)              (count, size text) from a product name: "4 × 160 g" -> (4, '160 g'), "32-pack" -> (32, '')
  product_words(name)     the words that say what a product is: brand-ish and "in olive oil" tails dropped

Only public product pages are read (no private search API). Once the person confirms what an item
is, its item number is remembered on the food (Food.product_info['costco_items']), so the next
receipt never needs a lookup for it.
"""
import html
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor

from django.core.cache import caches

from cookbook.helper.home_nutrition import words

# PDF text often loses the spaces: "2066220CH CHICKEN 16.99 N", "CLASSICO4CHE10.99 N"; a name starts with a letter
COSTCO_LINE = re.compile(r'^\s*(?:E\s+)?(\d{3,8})\s*([A-Za-z].*?)\s*(\d{1,4}\.\d{2})(-)?\s*([A-Z])?\s*$')
COSTCO_DISCOUNT = re.compile(r'^\s*(?:E\s+)?\d{3,8}\s*/\s*(\d{3,8})\s*(\d{1,4}\.\d{2})-\s*[A-Z]?\s*$')
DATE = re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b')
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/131.0 Safari/537.36')
SOURCES = [('costco.ca', 'https://www.costco.ca/p/-/x/{}'), ('costcobusinesscentre.ca', 'https://www.costcobusinesscentre.ca/p/-/x/{}')]
HIT_SECONDS, MISS_SECONDS = 60 * 60 * 24 * 60, 60 * 60 * 24
# words that describe a pack, not the food
PACK_WORDS = {'kg', 'g', 'ml', 'l', 'lb', 'oz', 'pack', 'pk', 'count', 'ct', 'x', 'variety', 'original', 'kirkland',
              'signature', 'club', 'family', 'size', 'value', 'bonus', 'tray', 'kit'}


def read_pdf(f):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(f.read()) if hasattr(f, 'read') else f)
    return '\n'.join((p.extract_text() or '') for p in reader.pages[:10])


def parse(text):
    lines = [l.rstrip() for l in (text or '').splitlines()]
    costco = any('COSTCO' in l.upper() or re.search(r'\bwhse\b|Member\s*$|THORNCLIFFE|WAREHOUSE', l, re.I) for l in lines) \
        or sum(bool(COSTCO_LINE.match(l)) for l in lines) >= 3
    date = None
    for l in lines:
        if m := DATE.search(l):
            mo, d, y = map(int, m.groups())
            if 1 <= mo <= 12 and 1 <= d <= 31:
                date = f'{y:04d}-{mo:02d}-{d:02d}'
                break
    if not costco:
        return {'store': None, 'date': date, 'items': []}
    items, by_no = [], {}
    for l in lines:
        if m := COSTCO_DISCOUNT.match(l):
            no, amount = m.group(1), float(m.group(2))
            if no in by_no:
                by_no[no]['discount'] = round(by_no[no]['discount'] + amount, 2)
            continue
        m = COSTCO_LINE.match(l)
        if not m:
            continue
        no, name, price, minus, flag = m.groups()
        if minus or re.match(r'^(SUB ?TOTAL|TOTAL|TAX|HST|GST|CHANGE)\b', name, re.I):
            continue
        row = {'line': l.strip()[:120], 'item_no': no, 'name': name.strip()[:64], 'price': float(price),
               'taxable': flag in ('Y', 'H', 'G', 'A'), 'discount': 0.0}
        items.append(row)
        by_no.setdefault(no, row)
    return {'store': 'Costco', 'date': date, 'items': items}


def _product_from_page(text, no):
    if no not in text:  # an unknown number can land on some other page; the real one names the item number
        return None
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', text, re.S):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        for x in (data if isinstance(data, list) else [data]):
            if isinstance(x, dict) and x.get('@type') == 'Product' and x.get('name'):
                image = x.get('image')
                if isinstance(image, list):
                    image = image[0] if image else ''
                return {'name': html.unescape(str(x['name'])).strip()[:160], 'image': str(image or '')[:500]}
    return None


def _fetch(url):
    from cookbook.helper.HelperFunctions import safe_request
    r = safe_request('GET', url, headers={'User-Agent': UA, 'Accept': 'text/html', 'Accept-Language': 'en-CA,en;q=0.9'}, timeout=12)
    return r.text if r.status_code == 200 else ''


def costco_product(no):
    no = re.sub(r'\D', '', str(no))[:10]
    if not no:
        return None
    cache = caches['default']
    key = f'home_costco_item_{no}'
    hit = cache.get(key)
    if hit is not None:
        return hit or None
    found = None
    for source, url in SOURCES:
        try:
            p = _product_from_page(_fetch(url.format(no)), no)
        except Exception:
            p = None
        if p:
            found = {**p, 'url': url.format(no), 'source': source}
            break
    cache.set(key, found or {}, HIT_SECONDS if found else MISS_SECONDS)
    return found


def costco_products(numbers):
    """item number -> product (or None), looked up a few at a time"""
    numbers = list(dict.fromkeys(numbers))
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(numbers, pool.map(costco_product, numbers)))


def pack(name):
    """(count, size) from a product name: 'Rio Mare Tuna, 4 × 160 g' -> (4, '160 g'); '32-pack' -> (32, '')"""
    n = name or ''
    if m := re.search(r'\b(\d{1,3})\s*[×xX]\s*(\d+(?:[.,]\d+)?\s*(?:kg|g|ml|mL|l|L|oz|lb))\b', n):
        return int(m.group(1)), m.group(2).replace(' ', ' ')
    if m := re.search(r'\b(\d{1,3})[- ]?(?:pack|pk|count|ct)\b', n, re.I):
        size = re.search(r'\b(\d+(?:[.,]\d+)?\s*(?:kg|g|ml|mL|l|L))\b', n)
        return int(m.group(1)), size.group(1) if size else ''
    size = re.search(r'\b(\d+(?:[.,]\d+)?\s*(?:kg|g|ml|mL|l|L|oz|lb))\b', n)
    return 1, size.group(1) if size else ''


def clean_name(name):
    """'Rio Mare Solid Light Tuna in Olive Oil, 4 × 160 g' -> 'Rio Mare Solid Light Tuna in Olive Oil'"""
    n = re.split(r',\s*\d|\s+\d+(?:[.,]\d+)?\s*(?:kg|g|ml|mL|L)\b|\s+\d+[- ]?pack\b', name or '', maxsplit=1)[0]
    n = re.sub(r'\s+(?:variety|value|family|club|bonus)\s+pack$', '', n.strip(' ,-'), flags=re.I)
    return re.sub(r'\s+', ' ', n).strip(' ,-')


def product_words(name):
    """what the product is: 'Rio Mare Solid Light Tuna in Olive Oil' -> {rio, mare, solid, light, tuna}"""
    head = re.split(r'\s+(?:in|with|en|avec)\s+', clean_name(name), maxsplit=1, flags=re.I)[0]
    return set(words(head)) - PACK_WORDS
