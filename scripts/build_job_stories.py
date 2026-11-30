#!/usr/bin/env python3
"""Turn job records in jobs/*.json into public job-story pages.

Reads: jobs/*.json, media/jobs/*, the city and service folders, sitemap.xml.
Writes: jobs/<slug>/index.html, jobs/index.html, jobs/zip-<zip>/index.html,
the JOBS block inside each drain-cleaning-<town>/index.html, and the
generated entries in sitemap.xml.

All validation runs before any file is written. With no job files the run
changes nothing.
"""
import argparse
import datetime
import html
import json
import re
import struct
import sys
from pathlib import Path

ORIGIN = 'https://projetkc.com'
PHONE_TEL = '+18165066243'
PHONE_TEXT = '(816) 506-6243'
CITY_PREFIX = 'drain-cleaning-'
START, END = '<!-- JOBS:START -->', '<!-- JOBS:END -->'
GENERATED_ATTR = 'data-generated="job-stories"'

# service folder -> name used in headings. Only folders that exist are used.
SERVICE_LABELS = {
    'drain-cleaning': 'Drain Cleaning',
    'hydro-jetting': 'Hydro Jetting',
    'camera-inspection': 'Camera Inspection',
    'sewer-line-cleaning': 'Sewer Line Cleaning',
    'sewer-repair': 'Sewer Repair',
    'emergency-drain-service': 'Emergency Drain Service',
    'commercial': 'Commercial Drain & Sewer Service',
}
REQUIRED = ['date', 'town', 'state', 'zip', 'service', 'headline', 'found', 'done', 'tech', 'photos']
OPTIONAL = ['property', 'result', 'review']
STAGES = ('before', 'after', 'other')
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp')
STATE_ZIP = {'MO': ('63', '64', '65'), 'KS': ('66', '67')}
MAX_PHOTO_WIDTH = 2000
MAX_PHOTO_BYTES = int(1.5 * 1024 * 1024)
HEADLINE_MIN, HEADLINE_MAX = 12, 45
IGNORED_JOBS_FILES = ('.gitkeep', '.DS_Store', 'index.html')

# ---- privacy scan -------------------------------------------------------
_DIR = r'(?:NE|NW|SE|SW|N|S|E|W|North|South|East|West)'
_CAP = r"[A-Z][a-z']+"
_ORD = r'\d+(?:st|nd|rd|th)'
_SUFFIX = (r'(?i:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ln|Lane|Blvd|Boulevard|Ct|Court|Way|Pl|Place|'
           r'Pkwy|Parkway|Cir|Circle|Ter|Terrace|Trl|Trail|Hwy|Highway|Loop|Pike)')
_SHORT_SUFFIX = r'(?i:St|Ave|Rd|Blvd|Dr|Ln|Ct|Pkwy|Hwy)'
# Words that may follow a 3-5 digit number without being a street name.
ALLOW_AFTER_NUMBER = (
    'January February March April May June July August September October November December '
    'Jan Feb Mar Apr Jun Jul Aug Sep Sept Oct Nov Dec '
    'Feet Foot Ft Inch Inches Gallons Gallon Gal Gpm Psi Minutes Minute Min Hours Hour Hr Days Day Years Year '
    'Weeks Week Pounds Lbs Degrees Percent Times Customers Homes Houses Units '
    'Pvc Abs Cast Clay Orangeburg Cement Concrete Copper Steel Iron Pipe Pipes Cleanout Ridgid Spartan '
    'North South East West Test').split()
_ADDRESS_RES = [
    re.compile(rf"\b\d{{1,6}}\s+(?:{_DIR}\.?\s+)?(?:{_CAP}|{_ORD})(?:\s+{_CAP})?\s+{_SUFFIX}\b"),
    re.compile(rf"\b{_CAP}\s+{_SHORT_SUFFIX}\b"),
    re.compile(r'\b(?:corner|intersection)\s+of\b', re.I),
    re.compile(r'\b(?:Apt|Apartment|Suite|Ste)\.?\s*#?\d+'),
    re.compile(r'\bP\.?\s?O\.?\s+box\b', re.I),
]
_PHONE_RE = re.compile(r'(?<![\w])(?:\+?1[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)|(?<![\w.])\d{3}[\s.\-]\d{4}(?!\d)')
_EMAIL_RES = [
    re.compile(r'[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+'),
    re.compile(r'\[(?:at|dot)\]', re.I),
    re.compile(r'\bat\s+(?:gmail|yahoo|hotmail|outlook|icloud|aol|msn|protonmail|comcast|sbcglobal)\b', re.I),
    re.compile(r'\bdot\s+(?:com|net|org|edu|gov|us|co)\b', re.I),
]
PLACEHOLDER_RE = re.compile(r'\b(?:todo|lorem|ipsum|tbd|placeholder)\b', re.I)


def _number_then_capital_word(town_names):
    allow = set(ALLOW_AFTER_NUMBER)
    for t in town_names:
        allow.add(re.sub(r"\s+", ' ', t))  # whole town names only, so "123 Oak" is still caught
    alt = '|'.join(re.escape(w) for w in sorted(allow, key=len, reverse=True))
    return re.compile(rf"\b\d{{3,5}}\s+(?:{_DIR}\.?\s+)?(?!(?i:{alt})\b)({_CAP})")


def scan_private(text, town_names=(), filename=False):
    """Return [(kind, matched_text)] for anything that looks like an address, phone or email."""
    found = []
    rules = list(_ADDRESS_RES)
    if not filename:
        rules.insert(1, _number_then_capital_word(town_names))
    for rx in rules:
        m = rx.search(text)
        if m:
            found.append(('a street address', m.group(0)))
            break
    m = _PHONE_RE.search(text)
    if m:
        found.append(('a phone number', m.group(0)))
    for rx in _EMAIL_RES:
        m = rx.search(text)
        if m:
            found.append(('an email address', m.group(0)))
            break
    return found


def letters(text):
    return len(re.findall(r'[^\W\d_]', text))


# ---------------------------------------------------------------- helpers

def esc(s):
    return html.escape(str(s), quote=True)


def ld(obj):
    """JSON for a script tag: valid JSON that cannot close the tag early."""
    return (json.dumps(obj, ensure_ascii=False).replace('<', '\\u003c')
            .replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))


def human_date(d):
    return f'{d.strftime("%B")} {d.day}, {d.year}'


def one_line(text):
    return re.sub(r'\s+', ' ', text).strip()


def trim_words(text, limit):
    text = one_line(text)
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    if text[limit - 1] != ' ':
        cut = cut.rsplit(' ', 1)[0] if ' ' in cut else cut
    return cut.rstrip(' ,;:-–—.') + '…'


def first_sentence(text):
    text = re.sub(r'^[^\w]+', '', one_line(text))
    m = re.match(r'(.+?[.!?])(?:\s|$)', text)
    return (m.group(1) if m else text).rstrip('.!? ')


def paragraphs(text):
    parts = [one_line(p) for p in re.split(r'[\r\n\u2028\u2029]+', text)]
    return '\n      '.join(f'<p>{esc(p)}</p>' for p in parts if p)


def read_raw(path):
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def write_raw(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def image_size(path):
    """(width, height) for jpg/png/webp, read from the file header. None if unreadable."""
    data = Path(path).read_bytes()
    try:
        if data[:8] == b'\x89PNG\r\n\x1a\n':
            return struct.unpack('>II', data[16:24])
        if data[:2] == b'\xff\xd8':
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                length = struct.unpack('>H', data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack('>HH', data[i + 5:i + 9])
                    return w, h
                i += 2 + length
            return None
        if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
            kind = data[12:16]
            if kind == b'VP8X':
                return (int.from_bytes(data[24:27], 'little') + 1, int.from_bytes(data[27:30], 'little') + 1)
            if kind == b'VP8L':
                bits = int.from_bytes(data[21:25], 'little')
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if kind == b'VP8 ':
                w, h = struct.unpack('<HH', data[26:30])
                return w & 0x3FFF, h & 0x3FFF
    except (struct.error, IndexError):
        return None
    return None


def _tiff_has_gps(t):
    """True when the TIFF/EXIF block in t has a non-empty GPS IFD (tag 0x8825 in IFD0)."""
    try:
        order = {b'II': '<', b'MM': '>'}.get(t[:2])
        if not order or struct.unpack(order + 'H', t[2:4])[0] != 42:
            return False
        ifd = struct.unpack(order + 'I', t[4:8])[0]
        for i in range(struct.unpack(order + 'H', t[ifd:ifd + 2])[0]):
            e = t[ifd + 2 + 12 * i: ifd + 14 + 12 * i]
            if struct.unpack(order + 'H', e[:2])[0] == 0x8825:
                gps = struct.unpack(order + 'I', e[8:12])[0]
                return struct.unpack(order + 'H', t[gps:gps + 2])[0] > 0
    except (struct.error, IndexError):
        return False
    return False


def has_gps(path):
    """True when a JPEG, WebP or PNG carries GPS location in its EXIF data."""
    data = Path(path).read_bytes()
    exif_blocks = []
    if data[:2] == b'\xff\xd8':
        i = 2
        while i + 4 <= len(data) and data[i] == 0xFF:
            marker = data[i + 1]
            if marker == 0xDA:
                break
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack('>H', data[i + 2:i + 4])[0]
            seg = data[i + 4:i + 2 + length]
            if marker == 0xE1 and seg[:6] == b'Exif\x00\x00':
                exif_blocks.append(seg[6:])
            i += 2 + length
    elif data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        i = 12
        while i + 8 <= len(data):
            kind, size = data[i:i + 4], struct.unpack('<I', data[i + 4:i + 8])[0]
            if kind == b'EXIF':
                body = data[i + 8:i + 8 + size]
                exif_blocks.append(body[6:] if body[:6] == b'Exif\x00\x00' else body)
            i += 8 + size + (size & 1)
    elif data[:8] == b'\x89PNG\r\n\x1a\n':
        i = 8
        while i + 8 <= len(data):
            size, kind = struct.unpack('>I', data[i:i + 4])[0], data[i + 4:i + 8]
            if kind == b'eXIf':
                exif_blocks.append(data[i + 8:i + 8 + size])
            i += 12 + size
    return any(_tiff_has_gps(b) for b in exif_blocks)


# ---------------------------------------------------------------- site discovery

class Site:
    def __init__(self, root):
        self.root = Path(root)
        self.towns = {}      # slug -> {'name','state','folder'}
        self.services = {}   # slug -> {'label','ga'}
        for folder in sorted(self.root.glob(CITY_PREFIX + '*/index.html')):
            slug = folder.parent.name[len(CITY_PREFIX):]
            text = folder.read_text(encoding='utf-8')
            name = re.search(r'<meta name="geo.placename" content="([^"]+)"', text)
            region = re.search(r'<meta name="geo.region" content="US-([A-Z]{2})"', text)
            if name and region:
                self.towns[slug] = {'name': html.unescape(name.group(1)), 'state': region.group(1), 'folder': folder.parent.name}
        for slug, label in SERVICE_LABELS.items():
            page = self.root / slug / 'index.html'
            if page.is_file():
                ga = re.search(r'<main[^>]*data-ga-service="([^"]+)"', page.read_text(encoding='utf-8'))
                self.services[slug] = {'label': label, 'ga': ga.group(1) if ga else None}
        self.shell = self._shell()

    def _shell(self):
        pick = self.root / (CITY_PREFIX + 'parkville') / 'index.html'
        if not pick.is_file():
            pages = sorted(self.root.glob(CITY_PREFIX + '*/index.html'))
            if not pages:
                return None
            pick = pages[0]
        text = pick.read_text(encoding='utf-8')
        head = re.search(r'(<link rel="icon" href=.*?)<script type="application/ld\+json">', text, re.S)
        pre = re.search(r'<body>\n(.*?)<main', text, re.S)
        post = re.search(r'(</main>.*)', text, re.S)
        if not (head and pre and post):
            return None
        return {'head_links': head.group(1).rstrip('\n'), 'pre_main': pre.group(1), 'post_main': post.group(1)}


# ---------------------------------------------------------------- validation

def load_jobs(site, errors):
    jobs_dir = site.root / 'jobs'
    town_names = [t['name'] for t in site.towns.values()]
    paths = []
    if jobs_dir.is_dir():
        for p in sorted(jobs_dir.iterdir()):
            if p.is_dir() or p.name in IGNORED_JOBS_FILES:
                continue
            if p.name.endswith('.json'):
                paths.append(p)
            else:
                errors.append(f'{p.name}: job files must end in lowercase ".json". Rename this file (or move it out of jobs/).')
    jobs = []
    today = datetime.date.today()
    for path in paths:
        n0 = len(errors)

        def err(msg, path=path):
            errors.append(f'{path.name}: {msg}')
        try:
            data = json.loads(path.read_bytes().decode('utf-8-sig'))
        except json.JSONDecodeError as e:
            err(f'the file is not valid JSON: {e.msg} at line {e.lineno}, column {e.colno}. Usual causes: curly quotes '
                f'instead of straight quotes ("), a comma after the last item, or a line break inside quoted text.')
            continue
        except UnicodeDecodeError:
            err('the file is not saved as UTF-8 text. Save it again as plain text (UTF-8).')
            continue
        if not isinstance(data, dict):
            err('top level must be an object')
            continue
        for key in REQUIRED:
            if key not in data or (key != 'photos' and data[key] in (None, '')):
                err(f'missing required field "{key}"')
        for key in data:
            if key not in REQUIRED + OPTIONAL:
                err(f'unknown field "{key}"')
        for key in ('town', 'state', 'zip', 'service', 'headline', 'found', 'done', 'tech', 'date'):
            if key in data and not isinstance(data[key], str):
                err(f'"{key}" must be text')
                data[key] = ''
        for key in ('property', 'result'):
            if key in data and not isinstance(data[key], str):
                err(f'"{key}" must be text')
                data[key] = ''
        texts = []  # (field label, text) scanned for private data
        for key in ('headline', 'found', 'done'):
            val = data.get(key, '').strip() if isinstance(data.get(key), str) else ''
            if key in data and isinstance(data[key], str) and not val and data[key]:
                err(f'"{key}" must contain real words (at least 3 letters), not just spaces')
            elif val and letters(val) < 3:
                err(f'"{key}" must contain real words (at least 3 letters)')
            elif val:
                data[key] = val
                texts.append((key, val))
        for key in ('result', 'property'):
            if key in data and isinstance(data[key], str):
                val = data[key].strip()
                if val and letters(val) < 3:
                    err(f'"{key}" must contain real words (at least 3 letters), or leave it out')
                elif val:
                    texts.append((key, val))
                data[key] = val
        headline = data.get('headline', '').strip() if isinstance(data.get('headline'), str) else ''
        if headline and not HEADLINE_MIN <= len(headline) <= HEADLINE_MAX:
            err(f'"headline" must be {HEADLINE_MIN} to {HEADLINE_MAX} characters (it is {len(headline)})')
        # date
        d = None
        if data.get('date'):
            try:
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', data['date']):
                    raise ValueError
                d = datetime.date.fromisoformat(data['date'])
                if d > today:
                    err(f'date {data["date"]} is in the future')
                    d = None
            except ValueError:
                err(f'bad date "{data["date"]}" (use YYYY-MM-DD)')
        # town / state / zip
        town = None
        if data.get('town'):
            want = data['town'].strip().lower()
            for slug, t in site.towns.items():
                if t['name'].lower() == want:
                    town = dict(t, slug=slug)
            if not town:
                err(f'unknown town "{data["town"]}" (no {CITY_PREFIX}<town> folder; run with --list-towns to see the names)')
            elif data.get('state') and data['state'] != town['state']:
                err(f'state "{data["state"]}" does not match {town["name"]} ({town["state"]})')
        if data.get('state') and data['state'] not in STATE_ZIP:
            err(f'state must be MO or KS, got "{data["state"]}"')
        if data.get('zip'):
            if not re.fullmatch(r'\d{5}', data['zip']):
                err(f'zip must be 5 digits, got "{data["zip"]}"')
            elif data.get('state') in STATE_ZIP and data['zip'][:2] not in STATE_ZIP[data['state']]:
                err(f'zip {data["zip"]} does not fit {data["state"]} (expected it to start with {" or ".join(STATE_ZIP[data["state"]])})')
        # service
        if data.get('service') and data['service'] not in site.services:
            err(f'unknown service "{data["service"]}" (use one of: {", ".join(sorted(site.services))})')
        # tech
        tech = data.get('tech', '').strip() if isinstance(data.get('tech'), str) else ''
        if tech and not re.fullmatch(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", tech):
            err('tech must be one first name, letters only (an apostrophe or hyphen inside the name is fine)')
        # file name
        if d and town:
            prefix = f'{data["date"]}-{town["slug"]}-'
            if not (path.stem.startswith(prefix) and re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', path.stem[len(prefix):] or '!')):
                err(f'file name must be {prefix}<short-slug>.json (lowercase letters, numbers, hyphens)')
        # photos
        photos = []
        raw = data.get('photos', [])
        if not isinstance(raw, list):
            err('"photos" must be a list')
            raw = []
        for i, p in enumerate(raw, 1):
            label = f'photo {i}'
            if not isinstance(p, dict) or set(p) - {'file', 'alt', 'stage'}:
                err(f'{label}: must be an object with file, alt, stage')
                continue
            fname, alt, stage = p.get('file'), p.get('alt'), p.get('stage')
            if not isinstance(fname, str) or not fname:
                err(f'{label}: "file" is required')
                continue
            if not re.fullmatch(r'[a-z0-9._-]+', fname) or fname.startswith('.'):
                err(f'{label}: file name "{fname}" may only use lowercase letters, numbers, dot, hyphen and underscore '
                    f'(no spaces, capitals or folders). Rename the file and the entry.')
                continue
            if not fname.endswith(IMAGE_EXT):
                err(f'{label} ({fname}): must end in .jpg, .jpeg, .png or .webp')
                continue
            stem = re.sub(r'\.[a-z0-9]+$', '', fname)
            for kind, matched in scan_private(re.sub(r'[-_.]+', ' ', stem).title(), town_names, filename=True):
                err(f'{label}: the file name "{fname}" looks like {kind} ("{matched}"). Rename the file. Reword this.')
            if not isinstance(alt, str) or letters(alt) < 3:
                err(f'{label} ({fname}): alt text is required (describe what the photo shows)')
                alt = ''
            else:
                alt = one_line(alt)
                texts.append((f'{label} alt', alt))
            stage = stage.lower() if isinstance(stage, str) else stage
            if stage not in STAGES:
                err(f'{label} ({fname}): stage must be before, after or other')
            f = site.root / 'media' / 'jobs' / fname
            size = None
            if not f.is_file():
                err(f'{label}: file not found at media/jobs/{fname}')
            else:
                size = image_size(f)
                if not size:
                    err(f'{label} ({fname}): could not read image size')
                else:
                    if size[0] > MAX_PHOTO_WIDTH:
                        err(f'{label} ({fname}): {size[0]} px wide; resize it to {MAX_PHOTO_WIDTH} px wide or less')
                    if f.stat().st_size > MAX_PHOTO_BYTES:
                        err(f'{label} ({fname}): {f.stat().st_size / 1048576:.1f} MB; resize or compress it to 1.5 MB or less')
                    if has_gps(f):
                        err(f'{label} ({fname}): this photo contains the location where it was taken (GPS data in the file). '
                            f'The location must be removed before it is published.')
            if size and alt:
                photos.append({'file': fname, 'alt': alt, 'stage': stage, 'w': size[0], 'h': size[1]})
        # review
        review = data.get('review')
        if review is not None:
            ok = (isinstance(review, dict) and set(review) == {'text', 'name'}
                  and all(isinstance(review[k], str) for k in review))
            if ok:
                review = {k: review[k].strip() for k in review}
                ok = letters(review['text']) >= 3 and letters(review['name']) >= 2
            if not ok:
                err('"review" must have real "text" and "name"')
                review = None
            else:
                texts.append(('review text', review['text']))
                texts.append(('review name', review['name']))
        # privacy + filler scan
        for label, text in texts:
            for kind, matched in scan_private(text, town_names):
                err(f'{label}: looks like {kind} ("{matched}"). Reword this.')
            m = PLACEHOLDER_RE.search(text)
            if m:
                err(f'{label}: contains placeholder word "{m.group(0)}". Reword this.')
        if len(errors) == n0:
            if not first_sentence(data['found']) or not first_sentence(data['done']):
                err('"found" and "done" must each contain a sentence')
                continue
            job = {'slug': path.stem, 'file': path.name}
            job.update(date=d, town=town, zip=data['zip'], service=data['service'], headline=one_line(data['headline']),
                       property=data.get('property', ''), found=data['found'].strip(),
                       done=data['done'].strip(), result=data.get('result', ''),
                       tech=tech, photos=photos, review=review)
            job['name'] = f'{site.services[job["service"]]["label"]} in {town["name"]}, {town["state"]}'
            job['url'] = f'/jobs/{job["slug"]}/'
            jobs.append(job)
    jobs.sort(key=lambda j: (j['date'], j['slug']), reverse=True)
    return jobs


# ---------------------------------------------------------------- page rendering

def page(site, *, title, desc, path, og_image=None, ld_blocks, main_attrs, body):
    s = site.shell
    url = ORIGIN + path
    og = f'<meta property="og:image" content="{esc(ORIGIN + og_image)}">\n' if og_image else ''
    card = 'summary_large_image' if og_image else 'summary'
    return f'''<!DOCTYPE html>
<html lang="en" class="no-js">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<meta name="theme-color" content="#0B0F14">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Pro Jet">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
{og}<meta name="twitter:card" content="{card}">
{s['head_links']}
<script type="application/ld+json">
{ld({"@context": "https://schema.org", "@graph": ld_blocks})}
</script>
</head>
<body>
{s['pre_main']}<main id="main" tabindex="-1"{main_attrs} {GENERATED_ATTR}>
{body}
</main>
{s['post_main'].replace('</main>', '', 1).lstrip(chr(10))}'''


def crumbs(items):
    lis = ''.join(f'<li><a href="{u}">{esc(t)}</a></li>' for t, u in items[:-1])
    return f'<ol class="crumbs"><li><a href="/">Home</a></li>{lis}<li aria-current="page">{esc(items[-1][0])}</li></ol>'


def breadcrumb_ld(items):
    pts = [('Home', '/')] + items
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": t, "item": ORIGIN + u} for i, (t, u) in enumerate(pts, 1)]}


def hero(crumb_items, h1, lede):
    cta = (f'<a class="btn btn--lg" href="tel:{PHONE_TEL}">Call {PHONE_TEXT}</a>\n'
           f'        <a class="btn btn--secondary btn--lg" href="/request-quote/">Request a Quote</a>')
    return f'''  <section class="page-hero" style="min-height:0">
    <div class="container">
      {crumbs(crumb_items)}
      <h1 style="max-width:24ch">{esc(h1)}</h1>
      <p class="lede">{lede}</p>
      <div class="hero__cta">
        {cta}
      </div>
    </div>
  </section>'''


def list_items(jobs, show_town=True):
    out = []
    for j in jobs:
        meta = human_date(j['date']) + (f' · {esc(j["town"]["name"])}, {j["town"]["state"]}' if show_town else '')
        out.append(f'<li><a href="{j["url"]}"><b>{esc(j["name"])}</b>'
                   f'<span>{esc(j["headline"])}</span><span>{meta}</span><em>Read the job</em></a></li>')
    return '\n        '.join(out)


def render_job(site, j, zip_pages):
    svc = site.services[j['service']]
    town = j['town']
    headline = f'{j["name"]}: {j["headline"]}'
    title = f'{headline} | Pro Jet'
    if len(title) > 65:
        title = headline
    desc = trim_words(f'{first_sentence(j["found"])}. {first_sentence(j["done"])}.', 155)
    iso = j['date'].isoformat()
    photo_urls = [f'{ORIGIN}/media/jobs/{p["file"]}' for p in j['photos']]
    article = {"@type": "Article", "headline": headline, "datePublished": iso,
               "url": ORIGIN + j['url'], "mainEntityOfPage": ORIGIN + j['url'],
               "about": {"@type": "Service", "name": svc['label'], "url": f'{ORIGIN}/{j["service"]}/'},
               "spatialCoverage": {"@type": "City", "name": town['name'], "address": {
                   "@type": "PostalAddress", "addressLocality": town['name'], "addressRegion": town['state'], "addressCountry": "US"}},
               "publisher": {"@id": ORIGIN + "/#business"}}
    if photo_urls:
        article['image'] = photo_urls
    crumb_items = [('Jobs', '/jobs/'), (j['name'], j['url'])]
    ld_blocks = [article, breadcrumb_ld(crumb_items)]
    zip_link = f'<a href="/jobs/zip-{j["zip"]}/">ZIP {j["zip"]}</a>' if j['zip'] in zip_pages else f'ZIP {j["zip"]}'
    facts = [f'Completed {human_date(j["date"])}', f'{esc(town["name"])}, {town["state"]} ({zip_link})']
    if j['property']:
        facts.append(f'Property: {esc(j["property"])}')
    facts.append(f'Technician: {esc(j["tech"])}')
    lede = ' · '.join(facts)
    sections = [f'''  <section class="section" aria-labelledby="found-title">
    <div class="container prose">
      <h2 id="found-title">What we found</h2>
      {paragraphs(j['found'])}
      <h2 id="done-title">What we did</h2>
      {paragraphs(j['done'])}''']
    if j['result']:
        sections[0] += f'''
      <h2 id="result-title">Result</h2>
      {paragraphs(j['result'])}'''
    sections[0] += '\n    </div>\n  </section>'
    if j['photos']:
        figs = []
        for p in j['photos']:
            cap = f'\n        <figcaption class="label">{p["stage"].capitalize()}</figcaption>' if p['stage'] != 'other' else ''
            figs.append(f'''      <figure style="margin:0 0 var(--s-6)">
        <img src="/media/jobs/{esc(p['file'])}" width="{p['w']}" height="{p['h']}" alt="{esc(p['alt'])}" loading="lazy">{cap}
      </figure>''')
        sections.append(f'''  <section class="section section--surface" aria-labelledby="photos-title">
    <div class="container">
      <h2 id="photos-title">Photos from the job</h2>
{chr(10).join(figs)}
    </div>
  </section>''')
    if j['review']:
        sections.append(f'''  <section class="section" aria-labelledby="review-title">
    <div class="container">
      <h2 id="review-title">What the customer said</h2>
      <article class="review">
        <blockquote>{esc(one_line(j['review']['text']))}</blockquote>
        <cite>{esc(one_line(j['review']['name']))}</cite>
      </article>
    </div>
  </section>''')
    sections.append(f'''  <section class="section section--surface" aria-labelledby="more-title">
    <div class="container prose">
      <h2 id="more-title">More about this work</h2>
      <ul>
        <li><a href="/{CITY_PREFIX}{town['slug']}/">Drain cleaning in {esc(town['name'])}, {town['state']}</a></li>
        <li><a href="/{j['service']}/">{esc(svc['label'])}</a></li>
        <li><a href="/jobs/">All job stories</a></li>
      </ul>
      <p><a class="btn btn--lg" href="tel:{PHONE_TEL}">Call {PHONE_TEXT}</a></p>
    </div>
  </section>''')
    attrs = f' data-ga-service="{svc["ga"]}"' if svc['ga'] else ''
    return page(site, title=title, desc=desc, path=j['url'], og_image=f'/media/jobs/{j["photos"][0]["file"]}' if j['photos'] else None,
                ld_blocks=ld_blocks, main_attrs=attrs,
                body=hero(crumb_items, headline, lede) + '\n\n' + '\n\n'.join(sections))


def group(jobs, keyfn):
    groups = {}
    for j in jobs:  # jobs are newest-first, so groups appear newest-first
        groups.setdefault(keyfn(j), []).append(j)
    return groups


def render_hub(site, jobs, zips):
    n = len(jobs)
    by_town = group(jobs, lambda j: (j['town']['name'], j['town']['state']))
    by_service = group(jobs, lambda j: j['service'])
    parts = []
    parts.append('  <section class="section" aria-labelledby="town-title">\n    <div class="container">\n      <h2 id="town-title">Jobs by town</h2>')
    for (name, st), js in by_town.items():
        parts.append(f'      <h3>{esc(name)}, {st}</h3>\n      <ul class="symptom-grid">\n        {list_items(js, show_town=False)}\n      </ul>')
    parts.append('    </div>\n  </section>')
    parts.append('  <section class="section section--surface" aria-labelledby="service-title">\n    <div class="container">\n      <h2 id="service-title">Jobs by service</h2>')
    for slug, js in by_service.items():
        parts.append(f'      <h3><a href="/{slug}/">{esc(site.services[slug]["label"])}</a></h3>\n      <ul class="symptom-grid">\n        {list_items(js)}\n      </ul>')
    parts.append('    </div>\n  </section>')
    if zips:
        links = '\n        '.join(f'<li><a href="/jobs/zip-{z}/">ZIP {z}</a></li>' for z in sorted(zips))
        parts.append(f'  <section class="section" aria-labelledby="zip-title">\n    <div class="container">\n      <h2 id="zip-title">Jobs by ZIP code</h2>\n      <ul class="also">\n        {links}\n      </ul>\n    </div>\n  </section>')
    crumb_items = [('Jobs', '/jobs/')]
    title = 'Job Stories in the Kansas City Metro | Pro Jet'
    desc = f'{n} finished drain and sewer job{"s" if n != 1 else ""} from Pro Jet, by town and service.'
    lede = f'{n} finished job{"s" if n != 1 else ""}, newest first.'
    ld_blocks = [{"@type": "CollectionPage", "name": 'Job stories', "url": f'{ORIGIN}/jobs/', "dateModified": jobs[0]['date'].isoformat()},
                 breadcrumb_ld(crumb_items)]
    return page(site, title=title, desc=desc, path='/jobs/', ld_blocks=ld_blocks, main_attrs='',
                body=hero(crumb_items, 'Job stories', lede) + '\n\n' + '\n\n'.join(parts))


def render_zip(site, z, jobs):
    n = len(jobs)
    crumb_items = [('Jobs', '/jobs/'), (f'ZIP {z}', f'/jobs/zip-{z}/')]
    title = f'Recent Jobs in ZIP {z} | Pro Jet'
    desc = f'{n} finished drain and sewer jobs from Pro Jet in ZIP {z}.'
    body = (hero(crumb_items, f'Recent jobs in ZIP {z}', f'{n} finished jobs, newest first.') +
            f'\n\n  <section class="section" aria-labelledby="zip-jobs-title">\n    <div class="container">\n      <h2 id="zip-jobs-title">Jobs in ZIP {z}</h2>\n'
            f'      <ul class="symptom-grid">\n        {list_items(jobs)}\n      </ul>\n    </div>\n  </section>')
    ld_blocks = [{"@type": "CollectionPage", "name": f'Recent jobs in ZIP {z}', "url": f'{ORIGIN}/jobs/zip-{z}/', "dateModified": jobs[0]['date'].isoformat()},
                 breadcrumb_ld(crumb_items)]
    return page(site, title=title, desc=desc, path=f'/jobs/zip-{z}/', ld_blocks=ld_blocks, main_attrs='', body=body)


def city_block(town, jobs):
    items = list_items(jobs[:3], show_town=False)
    return f"""{START}
  <section class="section section--tight" aria-labelledby="jobs-title">
    <div class="container">
      <p class="label">Job stories</p>
      <h2 id="jobs-title">Recent work in {esc(town['name'])}</h2>
      <ul class="symptom-grid">
        {items}
      </ul>
      <p><a href="/jobs/">See all jobs</a></p>
    </div>
  </section>
  {END}"""


# ---------------------------------------------------------------- build

MARKERS_RE = re.compile(re.escape(START) + r'.*?' + re.escape(END), re.S)
BLOCK_LINE_RE = re.compile(r'[ \t]*' + re.escape(START) + r'.*?' + re.escape(END) + r'[ \t]*\r?\n', re.S)
CTA_RE = re.compile(r'^([ \t]*)<section class="cta-band"', re.M)
JOB_URL_RE = re.compile(r'[ \t]*<url>\s*<loc>' + re.escape(ORIGIN) + r'/jobs/[^<]*</loc>.*?</url>[ \t]*(?:\r?\n)?', re.S)


def sitemap_entry(path, lastmod, prio):
    return f'<url><loc>{ORIGIN}{path}</loc><lastmod>{lastmod}</lastmod><changefreq>monthly</changefreq><priority>{prio}</priority></url>'


def newline_of(text):
    return '\r\n' if '\r\n' in text else '\n'


def update_city_page(rel, text, town, town_jobs, errors):
    """Return the new text of a city page. Only towns with jobs carry markers."""
    starts, ends = text.count(START), text.count(END)
    if (starts, ends) != (0, 0) and not (starts == 1 and ends == 1 and text.index(START) < text.index(END)):
        errors.append(f'{rel}: the {START} / {END} markers are damaged ({starts} start, {ends} end, or out of order). '
                      f'Leave exactly one pair, or remove both, then run again.')
        return text
    if not town_jobs:
        return BLOCK_LINE_RE.sub('', text, count=1)
    nl = newline_of(text)
    block = city_block(town, town_jobs).replace('\n', nl)
    if starts:
        return MARKERS_RE.sub(lambda m: block, text, count=1)
    cta = list(CTA_RE.finditer(text))
    if len(cta) != 1:
        errors.append(f'{rel}: expected exactly one cta-band section to place the jobs block before')
        return text
    m = cta[0]
    return text[:m.start()] + m.group(1) + block + nl + text[m.start():]


def update_sitemap(text, jobs, zips, errors):
    nl = newline_of(text)
    text = JOB_URL_RE.sub('', text)
    if not jobs:
        return text
    entries = [sitemap_entry('/jobs/', jobs[0]['date'].isoformat(), '0.6')]
    for z, js in sorted(zips.items()):
        entries.append(sitemap_entry(f'/jobs/zip-{z}/', js[0]['date'].isoformat(), '0.5'))
    for j in sorted(jobs, key=lambda j: j['slug']):
        entries.append(sitemap_entry(j['url'], j['date'].isoformat(), '0.6'))
    idx = text.rfind('</urlset>')
    if idx < 0:
        errors.append('sitemap.xml: no </urlset> found')
        return text
    line_start = text.rfind('\n', 0, idx) + 1
    if text[line_start:idx].strip() == '':
        return text[:line_start] + ''.join(f'  {e}{nl}' for e in entries) + text[line_start:]
    return text[:idx] + ''.join(entries) + text[idx:]


def build(root, out=None):
    """Returns (errors, changed_paths). Writes nothing when errors is non-empty."""
    root = Path(root)
    out = Path(out) if out else root
    site = Site(root)
    errors = []
    jobs = load_jobs(site, errors)
    if not errors and jobs and not site.shell:
        errors.append('no city page found to copy the page shell from')

    files = {}  # relative path -> text (only files that differ from the source)
    zips = {z: js for z, js in group(jobs, lambda j: j['zip']).items() if len(js) >= 2}
    if jobs and not errors:
        for j in jobs:
            files[f'jobs/{j["slug"]}/index.html'] = render_job(site, j, zips)
        files['jobs/index.html'] = render_hub(site, jobs, zips)
        for z, js in zips.items():
            files[f'jobs/zip-{z}/index.html'] = render_zip(site, z, js)

    by_town = group(jobs, lambda j: j['town']['slug'])
    for slug, t in site.towns.items():
        rel = f'{t["folder"]}/index.html'
        text = read_raw(root / rel)
        new = update_city_page(rel, text, t, by_town.get(slug, []), errors)
        if new != text:
            files[rel] = new
    sm = read_raw(root / 'sitemap.xml')
    new_sm = update_sitemap(sm, jobs, zips, errors)
    if new_sm != sm:
        files['sitemap.xml'] = new_sm
    if errors:
        return errors, []

    stale = []
    jobs_out = out / 'jobs'
    if jobs_out.is_dir():
        for p in sorted(jobs_out.glob('index.html')) + sorted(jobs_out.glob('*/index.html')):
            rel = p.relative_to(out).as_posix()
            if rel not in files and not (jobs and (rel == 'jobs/index.html' or rel in {f'jobs/{j["slug"]}/index.html' for j in jobs}
                                                  or rel in {f'jobs/zip-{z}/index.html' for z in zips})) \
                    and GENERATED_ATTR in p.read_text(encoding='utf-8'):
                stale.append(p)

    changed = []
    for rel, text in sorted(files.items()):
        dest = out / rel
        if dest.is_file() and read_raw(dest) == text:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        write_raw(dest, text)
        changed.append(rel)
    for p in stale:
        p.unlink()
        changed.append(p.relative_to(out).as_posix() + ' (removed)')
        if p.parent != jobs_out and not any(p.parent.iterdir()):
            p.parent.rmdir()
    return [], changed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent), help='site root (default: this repo)')
    ap.add_argument('--out', help='write generated files here instead of into --root')
    ap.add_argument('--list-towns', action='store_true', help='print the town names and file-name slugs that can be used, then exit')
    args = ap.parse_args(argv)
    if args.list_towns:
        site = Site(args.root)
        print('Town (use exactly as shown)  ->  file-name part')
        for slug, t in sorted(site.towns.items(), key=lambda kv: kv[1]['name']):
            print(f'  {t["name"]}, {t["state"]}  ->  {slug}')
        return 0
    errors, changed = build(args.root, args.out)
    if errors:
        print(f'{len(errors)} problem(s) found. Nothing was written.', file=sys.stderr)
        for e in errors:
            print(f'  - {e}', file=sys.stderr)
        return 1
    print(f'{len(changed)} file(s) changed.' if changed else 'No changes.')
    for c in changed:
        print(f'  {c}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
