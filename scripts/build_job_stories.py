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
REQUIRED = ['date', 'town', 'state', 'zip', 'service', 'found', 'done', 'tech', 'photos']
OPTIONAL = ['property', 'result', 'review']
STAGES = ('before', 'after', 'other')
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp')

STREET_WORDS = (r'st|street|ave|avenue|rd|road|dr|drive|ln|lane|blvd|boulevard|ct|court|way|pl|place|'
                r'pkwy|parkway|cir|circle|ter|terrace|trl|trail|hwy|highway|loop|row|pike')
ADDRESS_RES = [
    re.compile(r'\b\d{1,6}\s+(?:[A-Za-z0-9.\'-]+\s+){0,3}?(?:' + STREET_WORDS + r')\b', re.I),
    re.compile(r'\b(?:apt|apartment|unit|suite|ste)\.?\s*#?\s*\d+', re.I),
    re.compile(r'\bP\.?\s?O\.?\s+box\b', re.I),
]
PHONE_RE = re.compile(r'(?<![\w])(?:\+?1[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)|\b\d{3}[\s.\-]\d{4}\b')
EMAIL_RE = re.compile(r'[\w.+\-]+\s*(?:@|\[at\]|\(at\))\s*[\w\-]+', re.I)
PLACEHOLDER_RE = re.compile(r'\b(?:todo|lorem|ipsum|tbd|placeholder)\b', re.I)


# ---------------------------------------------------------------- helpers

def esc(s):
    return html.escape(str(s), quote=True)


def ld(obj):
    """JSON for a script tag: valid JSON that cannot close the tag early."""
    return json.dumps(obj, ensure_ascii=False).replace('<', '\\u003c')


def human_date(d):
    return f'{d.strftime("%B")} {d.day}, {d.year}'


def trim_words(text, limit):
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if text[limit] != ' ':
        cut = cut.rsplit(' ', 1)[0] if ' ' in cut else cut
    return cut.rstrip(' ,;:-–—.')


def first_sentence(text):
    text = re.sub(r'\s+', ' ', text).strip()
    m = re.match(r'(.+?[.!?])(?:\s|$)', text)
    return (m.group(1) if m else text).rstrip('.!? ')


def image_size(path):
    """(width, height) for jpg/png/webp, read from the file header. None if unreadable."""
    data = path.read_bytes()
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
    jobs = []
    for path in sorted(jobs_dir.glob('*.json')) if jobs_dir.is_dir() else []:
        n0 = len(errors)

        def err(msg, path=path):
            errors.append(f'{path.name}: {msg}')
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, UnicodeDecodeError) as e:
            err(f'not valid JSON ({e})')
            continue
        if not isinstance(data, dict):
            err('top level must be an object')
            continue
        for key in REQUIRED:
            if key not in data or data[key] in (None, '', []) and key != 'photos':
                err(f'missing required field "{key}"')
        for key in data:
            if key not in REQUIRED + OPTIONAL:
                err(f'unknown field "{key}"')
        job = {'slug': path.stem, 'file': path.name}
        for key in ('town', 'state', 'zip', 'service', 'found', 'done', 'tech', 'date'):
            if key in data and not isinstance(data[key], str):
                err(f'"{key}" must be text')
                data[key] = ''
        texts = []  # (field label, text) scanned for private data
        for key in ('found', 'done', 'result', 'property', 'tech'):
            if isinstance(data.get(key), str):
                texts.append((key, data[key]))
            elif key in data and key in OPTIONAL:
                err(f'"{key}" must be text')
        # date
        d = None
        if data.get('date'):
            try:
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', data['date']):
                    raise ValueError
                d = datetime.date.fromisoformat(data['date'])
            except ValueError:
                err(f'bad date "{data["date"]}" (use YYYY-MM-DD)')
        # town
        town = None
        if data.get('town'):
            want = data['town'].strip().lower()
            for slug, t in site.towns.items():
                if t['name'].lower() == want:
                    town = dict(t, slug=slug)
            if not town:
                err(f'unknown town "{data["town"]}" (no {CITY_PREFIX}<town> folder)')
            elif data.get('state') and data['state'] != town['state']:
                err(f'state "{data["state"]}" does not match {town["name"]} ({town["state"]})')
        if data.get('state') and data['state'] not in ('MO', 'KS'):
            err(f'state must be MO or KS, got "{data["state"]}"')
        if data.get('zip') and not re.fullmatch(r'\d{5}', data['zip']):
            err(f'zip must be 5 digits, got "{data["zip"]}"')
        # service
        if data.get('service') and data['service'] not in site.services:
            err(f'unknown service "{data["service"]}" (use one of: {", ".join(sorted(site.services))})')
        # tech
        tech = data.get('tech', '')
        if isinstance(tech, str) and tech and (len(tech.split()) != 1):
            err('tech must be one first name only')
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
            if not isinstance(fname, str) or not fname or '/' in fname or '\\' in fname or fname.startswith('.'):
                err(f'{label}: "file" must be a plain file name in media/jobs/')
                continue
            if not isinstance(alt, str) or not alt.strip():
                err(f'{label} ({fname}): alt text is required')
            else:
                texts.append((f'{label} alt', alt))
            if stage not in STAGES:
                err(f'{label} ({fname}): stage must be before, after or other')
            f = site.root / 'media' / 'jobs' / fname
            size = None
            if not f.is_file():
                err(f'{label}: file not found at media/jobs/{fname}')
            elif not fname.lower().endswith(IMAGE_EXT):
                err(f'{label} ({fname}): must be jpg, png or webp')
            else:
                size = image_size(f)
                if not size:
                    err(f'{label} ({fname}): could not read image size')
            if size and isinstance(alt, str) and alt.strip():
                photos.append({'file': fname, 'alt': alt.strip(), 'stage': stage, 'w': size[0], 'h': size[1]})
        # review
        review = data.get('review')
        if review is not None:
            if not isinstance(review, dict) or set(review) != {'text', 'name'} or not all(isinstance(review[k], str) and review[k].strip() for k in review):
                err('"review" must have non-empty text and name')
                review = None
            else:
                texts.append(('review text', review['text']))
                texts.append(('review name', review['name']))
        # privacy + filler scan
        for label, text in texts:
            for rx in ADDRESS_RES:
                m = rx.search(text)
                if m:
                    err(f'{label}: looks like a street address ("{m.group(0)}")')
                    break
            m = PHONE_RE.search(text)
            if m:
                err(f'{label}: looks like a phone number ("{m.group(0)}")')
            m = EMAIL_RE.search(text)
            if m:
                err(f'{label}: looks like an email address ("{m.group(0)}")')
            m = PLACEHOLDER_RE.search(text)
            if m:
                err(f'{label}: contains placeholder word "{m.group(0)}"')
        if len(errors) == n0:
            job.update(date=d, town=town, zip=data['zip'], service=data['service'],
                       property=(data.get('property') or '').strip(), found=data['found'].strip(),
                       done=data['done'].strip(), result=(data.get('result') or '').strip(),
                       tech=tech.strip(), photos=photos, review=review)
            job['name'] = f'{site.services[job["service"]]["label"]} in {town["name"]}, {town["state"]}'
            job['finding'] = first_sentence(job['found'])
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
    return f'''  <section class="page-hero">
    <div class="container">
      {crumbs(crumb_items)}
      <h1>{esc(h1)}</h1>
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
                   f'<span>{esc(trim_words(j["finding"], 110))}</span><span>{meta}</span><em>Read the job</em></a></li>')
    return '\n        '.join(out)


def render_job(site, j, zip_pages):
    svc = site.services[j['service']]
    town = j['town']
    short_budget = 65 - len(f'{j["name"]}:  | Pro Jet')
    finding = trim_words(j['finding'], short_budget) if short_budget >= 12 else ''
    headline = f'{j["name"]}: {finding}' if finding else j['name']
    title = f'{headline} | Pro Jet'
    desc = trim_words(f'{j["finding"]}. {first_sentence(j["done"])}.', 155)
    iso = j['date'].isoformat()
    photo_urls = [f'{ORIGIN}/media/jobs/{p["file"]}' for p in j['photos']]
    article = {"@type": "Article", "headline": trim_words(headline, 110), "datePublished": iso,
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
      <p>{esc(j['found'])}</p>
      <h2 id="done-title">What we did</h2>
      <p>{esc(j['done'])}</p>''']
    if j['result']:
        sections[0] += f'''
      <h2 id="result-title">Result</h2>
      <p>{esc(j['result'])}</p>'''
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
        <blockquote>{esc(j['review']['text'])}</blockquote>
        <cite>{esc(j['review']['name'])}</cite>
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
    if not jobs:
        return f'{START}{END}'
    items = list_items(jobs[:3], show_town=False)
    return f'''{START}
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
  {END}'''


# ---------------------------------------------------------------- build

BLOCK_RE = re.compile(r'  ' + re.escape(START) + r'.*?' + re.escape(END) + r'\n', re.S)


def sitemap_entry(path, lastmod, prio):
    return f'  <url><loc>{ORIGIN}{path}</loc><lastmod>{lastmod}</lastmod><changefreq>monthly</changefreq><priority>{prio}</priority></url>'


def build(root, out=None):
    """Returns (errors, changed_paths). Writes nothing when errors is non-empty."""
    root = Path(root)
    out = Path(out) if out else root
    site = Site(root)
    errors = []
    jobs = load_jobs(site, errors)
    if errors:
        return errors, []
    if jobs and not site.shell:
        return ['no city page found to copy the page shell from'], []

    files = {}  # relative path -> text
    zips = {z: js for z, js in group(jobs, lambda j: j['zip']).items() if len(js) >= 2}
    if jobs:
        for j in jobs:
            files[f'jobs/{j["slug"]}/index.html'] = render_job(site, j, zips)
        files['jobs/index.html'] = render_hub(site, jobs, zips)
        for z, js in zips.items():
            files[f'jobs/zip-{z}/index.html'] = render_zip(site, z, js)

    # city pages
    by_town = group(jobs, lambda j: j['town']['slug'])
    for slug, t in site.towns.items():
        rel = f'{t["folder"]}/index.html'
        text = (root / rel).read_text(encoding='utf-8')
        if jobs:
            block = city_block(t, by_town.get(slug, []))
            if START in text:
                new = re.sub(re.escape(START) + r'.*?' + re.escape(END), lambda m: block, text, count=1, flags=re.S)
            else:
                marker = '  <section class="cta-band"'
                if text.count(marker) != 1:
                    return [f'{rel}: expected exactly one cta-band section to place the jobs block before'], []
                new = text.replace(marker, f'  {START}{END}\n{marker}', 1)
                new = re.sub(re.escape(START) + r'.*?' + re.escape(END), lambda m: block, new, count=1, flags=re.S)
        else:
            new = BLOCK_RE.sub('', text)
        if new != text or out != root:
            files[rel] = new

    # sitemap
    sm = (root / 'sitemap.xml').read_text(encoding='utf-8')
    lines = [l for l in sm.split('\n') if f'<loc>{ORIGIN}/jobs/' not in l]
    gen = []
    if jobs:
        gen.append(sitemap_entry('/jobs/', jobs[0]['date'].isoformat(), '0.6'))
        for z, js in sorted(zips.items()):
            gen.append(sitemap_entry(f'/jobs/zip-{z}/', js[0]['date'].isoformat(), '0.5'))
        for j in sorted(jobs, key=lambda j: j['slug']):
            gen.append(sitemap_entry(j['url'], j['date'].isoformat(), '0.6'))
    idx = max(i for i, l in enumerate(lines) if l.strip() == '</urlset>')
    lines[idx:idx] = gen
    new_sm = '\n'.join(lines)
    if new_sm != sm or out != root:
        files['sitemap.xml'] = new_sm

    # stale generated pages
    stale = []
    jobs_out = out / 'jobs'
    if jobs_out.is_dir():
        for p in sorted(jobs_out.glob('index.html')) + sorted(jobs_out.glob('*/index.html')):
            rel = p.relative_to(out).as_posix()
            if rel not in files and GENERATED_ATTR in p.read_text(encoding='utf-8'):
                stale.append(p)

    changed = []
    for rel, text in sorted(files.items()):
        dest = out / rel
        if dest.is_file() and dest.read_text(encoding='utf-8') == text:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding='utf-8')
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
    args = ap.parse_args(argv)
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
