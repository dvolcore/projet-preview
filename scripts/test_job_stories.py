import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import build_job_stories as bjs

REPO = Path(__file__).resolve().parent.parent
FIX = REPO / 'tests' / 'fixtures' / 'job-stories'
SERVICES = ['drain-cleaning', 'hydro-jetting', 'camera-inspection', 'sewer-line-cleaning', 'sewer-repair', 'emergency-drain-service', 'commercial']
TOWNS = ['parkville', 'olathe']
K1 = '2026-11-02-parkville-test-kitchen-line.json'
K2 = '2026-11-05-parkville-test-main-line.json'
K3 = '2026-11-07-olathe-test-floor-drain.json'
PARKVILLE = 'drain-cleaning-parkville/index.html'
OLATHE = 'drain-cleaning-olathe/index.html'
TOWN_NAMES = [t['name'] for t in bjs.Site(REPO).towns.values()]

# Table-driven privacy cases: (text, should_be_rejected)
PRIVACY_PASS = [
    '3 way cleanout', '3 feet from the street', '30 ft to the street',
    'grease built up over a 4 inch row of fittings', 'customer in unit 4 of the building',
    '1 trail of grease down the drive', 'arrived @ 3pm', 'line (at) the curb', 'cleared 40 feet of line',
    '4 inch cast iron', 'roots at 62 ft', '2 story house', 'main St cleanout', '4000 PSI', 'jetted 120 feet',
    'built in 1962', 'on November 5',
]
PRIVACY_REJECT = [
    '123 N. Oak', 'at 4521 Maple', '4521 Maple', '1234 Main', '12345 NW Prairie View', 'on Wornall Rd near 75th',
    'corner of Oak and 5th', 'name at gmail dot com', '4521 Maple Ave', '200 W 47th St', '816-555-0123',
    '8165550123', '(816) 555 0123', '555-0123', 'a@b.com', 'name[at]gmail',
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in SERVICES + ['drain-cleaning-' + t for t in TOWNS]:
            shutil.copytree(REPO / name, self.root / name)
        shutil.copy(REPO / 'sitemap.xml', self.root / 'sitemap.xml')
        shutil.copytree(FIX / 'media', self.root / 'media')
        (self.root / 'jobs').mkdir()
        self.original = self.snapshot()

    def add(self, *names):
        for n in names:
            shutil.copy(FIX / 'jobs' / n, self.root / 'jobs' / n)

    def edit(self, name, **changes):
        """Write a changed copy of a fixture job (None deletes a field)."""
        data = json.loads((FIX / 'jobs' / name).read_text())
        for k, v in changes.items():
            if v is None:
                data.pop(k, None)
            else:
                data[k] = v
        (self.root / 'jobs' / name).write_text(json.dumps(data))

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in sorted(self.root.rglob('*')) if p.is_file()}

    def run_ok(self):
        errors, changed = bjs.build(self.root)
        self.assertEqual(errors, [])
        return changed

    def text(self, rel):
        return (self.root / rel).read_text(encoding='utf-8')

    def raw(self, rel):
        return (self.root / rel).read_bytes()

    def ld(self, html):
        m = re.search(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', html, re.S)
        return json.loads(m.group(1))['@graph']

    def rejected(self, name, fragment, **changes):
        self.edit(name, **changes)
        before = self.snapshot()
        errors, changed = bjs.build(self.root)
        self.assertTrue(any(fragment in e for e in errors), (fragment, errors))
        self.assertEqual(changed, [])
        self.assertEqual(self.snapshot(), before)  # nothing written
        return errors

    def photo(self, **kw):
        p = {'file': 'test-after.webp', 'alt': 'Test photo of a clean drain', 'stage': 'after'}
        p.update(kw)
        return [p]


class ValidJob(Base):
    def test_job_page(self):
        self.add(K1)
        self.run_ok()
        slug = K1[:-5]
        html = self.text(f'jobs/{slug}/index.html')
        self.assertEqual(html.count('<h1'), 1)
        self.assertIn(f'<link rel="canonical" href="https://projetkc.com/jobs/{slug}/">', html)
        self.assertIn('href="tel:+18165066243"', html)
        self.assertIn('(816) 506-6243', html)
        self.assertIn('width="64" height="48"', html)   # jpg
        self.assertIn('width="80" height="60"', html)   # webp
        self.assertIn('width="32" height="24"', html)   # png
        self.assertIn('alt="Test photo of the same pipe after cleaning"', html)
        self.assertIn('loading="lazy"', html)
        self.assertIn('href="/drain-cleaning-parkville/"', html)
        self.assertIn('href="/hydro-jetting/"', html)
        self.assertIn('<section class="page-hero" style="min-height:0">', html)
        h1 = re.search(r'<h1[^>]*>(.*?)</h1>', html).group(1)
        self.assertEqual(h1, 'Hydro Jetting in Parkville, MO: Grease-packed kitchen line jetted')
        title = re.search(r'<title>(.*?)</title>', html).group(1)
        self.assertEqual(title, h1)                     # 75 chars with the suffix, so the suffix is dropped
        graph = self.ld(html)
        article = next(n for n in graph if n['@type'] == 'Article')
        self.assertEqual(article['datePublished'], '2026-11-02')
        self.assertEqual(len(article['image']), 3)
        self.assertEqual(article['about']['name'], 'Hydro Jetting')
        self.assertEqual(article['spatialCoverage']['name'], 'Parkville')
        self.assertEqual(article['spatialCoverage']['address']['addressRegion'], 'MO')
        self.assertEqual(article['publisher'], {'@id': 'https://projetkc.com/#business'})
        self.assertTrue(any(n['@type'] == 'BreadcrumbList' for n in graph))
        for banned in ('TODO', 'lorem', 'Lorem', 'placeholder'):
            self.assertNotIn(banned, html)

    def test_title_keeps_suffix_when_it_fits(self):
        self.add(K3)
        self.edit(K3, headline='Floor drain cleared')
        self.run_ok()
        title = re.search(r'<title>(.*?)</title>', self.text(f'jobs/{K3[:-5]}/index.html')).group(1)
        self.assertEqual(title, 'Drain Cleaning in Olathe, KS: Floor drain cleared | Pro Jet')
        self.assertLessEqual(len(title), 65)

    def test_title_never_cut_mid_phrase(self):
        self.add(K1, K2, K3)
        self.run_ok()
        for k in (K1, K2, K3):
            html = self.text(f'jobs/{k[:-5]}/index.html')
            title = re.search(r'<title>(.*?)</title>', html).group(1)
            self.assertLessEqual(len(title), 75)
            headline = json.loads((FIX / 'jobs' / k).read_text())['headline']
            self.assertIn(headline, title)

    def test_job_without_photos_or_optional_fields(self):
        self.add(K2)
        self.run_ok()
        html = self.text(f'jobs/{K2[:-5]}/index.html')
        self.assertEqual(html.count('<h1'), 1)
        self.assertNotIn('Photos from the job', html)
        self.assertNotIn('What the customer said', html)
        self.assertNotIn('>Result<', html)
        article = next(n for n in self.ld(html) if n['@type'] == 'Article')
        self.assertNotIn('image', article)

    def test_newlines_become_paragraphs(self):
        self.add(K1)
        self.edit(K1, found='First part of what we found.\nSecond part <b>here</b>.\r\n\r\nThird part.')
        self.run_ok()
        html = self.text(f'jobs/{K1[:-5]}/index.html')
        self.assertIn('<p>First part of what we found.</p>', html)
        self.assertIn('<p>Second part &lt;b&gt;here&lt;/b&gt;.</p>', html)
        self.assertIn('<p>Third part.</p>', html)

    def test_stage_case_insensitive(self):
        self.add(K1)
        self.edit(K1, photos=self.photo(stage='AFTER'))
        self.run_ok()
        self.assertIn('<figcaption class="label">After</figcaption>', self.text(f'jobs/{K1[:-5]}/index.html'))

    def test_hub(self):
        self.add(K1, K3)
        self.run_ok()
        hub = self.text('jobs/index.html')
        self.assertEqual(hub.count('<h1'), 1)
        self.assertLess(hub.index(K3[:-5]), hub.index(K1[:-5]))  # newest first
        self.assertIn('Olathe, KS', hub)
        self.assertIn('Parkville, MO', hub)
        self.assertIn('Drain Cleaning', hub)
        self.assertIn('Hydro Jetting', hub)
        self.assertIn('Grease-packed kitchen line jetted', hub)
        self.assertIn('<link rel="canonical" href="https://projetkc.com/jobs/">', hub)
        self.assertIn('href="tel:+18165066243"', hub)
        self.assertIn('style="min-height:0"', hub)
        self.ld(hub)

    def test_zip_page_only_at_two_jobs(self):
        self.add(K1, K3)
        self.run_ok()
        self.assertFalse((self.root / 'jobs/zip-64152').exists())
        self.assertNotIn('/jobs/zip-', self.text('sitemap.xml'))
        self.add(K2)
        self.run_ok()
        z = self.text('jobs/zip-64152/index.html')
        self.assertEqual(z.count('<h1'), 1)
        self.assertIn(K1[:-5], z)
        self.assertIn(K2[:-5], z)
        self.assertNotIn(K3[:-5], z)
        self.assertIn('<link rel="canonical" href="https://projetkc.com/jobs/zip-64152/">', z)
        self.assertIn('href="tel:+18165066243"', z)
        self.assertIn('style="min-height:0"', z)
        self.ld(z)
        self.assertIn('/jobs/zip-64152/', self.text('sitemap.xml'))
        self.assertIn('href="/jobs/zip-64152/"', self.text(f'jobs/{K1[:-5]}/index.html'))
        (self.root / 'jobs' / K2).unlink()
        self.run_ok()
        self.assertFalse((self.root / 'jobs/zip-64152').exists())
        self.assertNotIn('/jobs/zip-', self.text('sitemap.xml'))

    def test_partial_removal(self):
        self.add(K1, K2, K3)
        self.run_ok()
        (self.root / 'jobs' / K2).unlink()
        self.run_ok()
        self.assertFalse((self.root / 'jobs' / K2[:-5]).exists())
        self.assertFalse((self.root / 'jobs/zip-64152').exists())
        hub, city, sm = self.text('jobs/index.html'), self.text(PARKVILLE), self.text('sitemap.xml')
        self.assertNotIn(K2[:-5], hub + city + sm)
        self.assertIn(K1[:-5], hub)
        self.assertIn(K1[:-5], city)
        self.assertEqual(sm.count('/jobs/'), 3)   # hub + 2 remaining jobs
        self.assertNotIn('zip-64152', sm)
        # last Parkville job goes: Parkville restored exactly, Olathe keeps its block
        (self.root / 'jobs' / K1).unlink()
        self.run_ok()
        self.assertEqual(self.raw(PARKVILLE), self.original[PARKVILLE])
        self.assertIn(bjs.START, self.text(OLATHE))
        self.assertFalse((self.root / 'jobs' / K1[:-5]).exists())
        self.assertIn('Olathe', self.text('jobs/index.html'))
        self.assertNotIn('Parkville, MO', self.text('jobs/index.html'))

    def test_only_towns_with_jobs_get_markers(self):
        self.add(K1)
        changed = self.run_ok()
        self.assertEqual(self.raw(OLATHE), self.original[OLATHE])
        self.assertIn(PARKVILLE, changed)
        self.assertNotIn(OLATHE, changed)
        self.assertEqual(sum(1 for c in changed if c.endswith('/index.html') and c.startswith('drain-cleaning-')), 1)

    def test_sitemap_gains_exactly_new_urls(self):
        before = self.text('sitemap.xml')
        self.add(K1, K3)
        self.run_ok()
        after = self.text('sitemap.xml')
        old_lines, new_lines = before.split('\n'), after.split('\n')
        added = [l for l in new_lines if l not in old_lines]
        self.assertEqual(sorted(re.search(r'<loc>(.*?)</loc>', l).group(1) for l in added),
                         sorted(['https://projetkc.com/jobs/', f'https://projetkc.com/jobs/{K1[:-5]}/', f'https://projetkc.com/jobs/{K3[:-5]}/']))
        self.assertEqual([l for l in old_lines if l not in new_lines], [])
        self.assertTrue(all('<changefreq>' in l and '<priority>' in l for l in added))
        for n in (K1, K3):
            (self.root / 'jobs' / n).unlink()
        self.run_ok()
        self.assertEqual(self.snapshot(), self.original)

    def test_second_run_identical(self):
        self.add(K1, K2, K3)
        self.run_ok()
        first = self.snapshot()
        changed = self.run_ok()
        self.assertEqual(changed, [])
        self.assertEqual(self.snapshot(), first)

    def test_zero_jobs_changes_nothing(self):
        self.assertEqual(self.run_ok(), [])
        self.assertEqual(self.snapshot(), self.original)
        self.assertFalse((self.root / 'jobs/index.html').exists())
        self.assertNotIn(bjs.START, self.text(PARKVILLE))

    def test_out_option_leaves_root_untouched(self):
        self.add(K1)
        before = self.snapshot()
        out = self.root.parent / (self.root.name + '-out')
        self.addCleanup(shutil.rmtree, out, True)
        errors, changed = bjs.build(self.root, out)
        self.assertEqual(errors, [])
        self.assertEqual(self.snapshot(), before)
        self.assertTrue((out / 'jobs' / K1[:-5] / 'index.html').is_file())
        self.assertIn(bjs.START, (out / PARKVILLE).read_text())

    def test_out_with_zero_jobs_writes_nothing(self):
        out = self.root.parent / (self.root.name + '-out2')
        self.addCleanup(shutil.rmtree, out, True)
        self.assertEqual(bjs.build(self.root, out), ([], []))
        self.assertFalse(out.exists())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bjs.main(['--root', str(self.root), '--out', str(out)]), 0)
        self.assertEqual(buf.getvalue().strip(), 'No changes.')
        self.assertFalse(out.exists())

    def test_list_towns(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bjs.main(['--root', str(REPO), '--list-towns']), 0)
        self.assertIn("Lee's Summit, MO  ->  lees-summit", buf.getvalue())
        self.assertIn('Kansas City, MO  ->  kansas-city-mo', buf.getvalue())


class CityMarkers(Base):
    def block(self, text):
        return re.search(r'[ \t]*' + re.escape(bjs.START) + r'.*?' + re.escape(bjs.END) + r'\n', text, re.S).group(0)

    def test_inserted_replaced_not_duplicated(self):
        self.add(K1)
        self.run_ok()
        city = self.text(PARKVILLE)
        self.assertEqual((city.count(bjs.START), city.count(bjs.END)), (1, 1))
        self.assertIn('Recent work in Parkville', city)
        self.assertLess(city.index(bjs.END), city.index('<section class="cta-band"'))
        self.add(K2)
        self.run_ok()
        city = self.text(PARKVILLE)
        self.assertEqual(city.count(bjs.START), 1)
        self.assertEqual(city.count('Recent work in Parkville'), 1)
        self.assertIn(f'/jobs/{K2[:-5]}/', city)

    def test_newest_three(self):
        self.add(K1, K2)
        extra = json.loads((FIX / 'jobs' / K1).read_text())
        for i, day in enumerate(('2026-11-08', '2026-11-09'), 1):
            extra['date'] = day
            (self.root / 'jobs' / f'{day}-parkville-test-extra-{i}.json').write_text(json.dumps(extra))
        self.run_ok()
        city = self.text(PARKVILLE)
        block = city[city.index(bjs.START):city.index(bjs.END)]
        self.assertEqual(block.count('<li>'), 3)
        self.assertNotIn(K1[:-5], block)

    def test_outside_content_byte_identical(self):
        self.add(K1, K2)
        self.run_ok()
        stripped = bjs.BLOCK_LINE_RE.sub('', self.text(PARKVILLE))
        self.assertEqual(stripped.encode(), self.original[PARKVILLE])
        self.add(K3)
        self.run_ok()
        self.assertEqual(bjs.BLOCK_LINE_RE.sub('', self.text(PARKVILLE)).encode(), self.original[PARKVILLE])

    def test_restore_byte_for_byte_with_other_towns_remaining(self):
        self.add(K1, K3)
        self.run_ok()
        (self.root / 'jobs' / K1).unlink()
        self.run_ok()
        self.assertEqual(self.raw(PARKVILLE), self.original[PARKVILLE])
        self.assertIn(bjs.START, self.text(OLATHE))

    def test_indentation_ignored(self):
        self.add(K1)
        self.run_ok()
        page = self.root / PARKVILLE
        page.write_text(page.read_text().replace('  ' + bjs.START, '\t\t   ' + bjs.START, 1))
        self.add(K2)
        self.run_ok()
        city = self.text(PARKVILLE)
        self.assertEqual((city.count(bjs.START), city.count(bjs.END)), (1, 1))
        self.assertIn(K2[:-5], city)
        for n in (K1, K2):
            (self.root / 'jobs' / n).unlink()
        self.run_ok()
        self.assertEqual(self.raw(PARKVILLE), self.original[PARKVILLE])

    def damaged(self, mutate, fragment='markers are damaged'):
        self.add(K1)
        self.run_ok()
        page = self.root / PARKVILLE
        page.write_text(mutate(page.read_text()))
        self.add(K2)
        before = self.snapshot()
        errors, changed = bjs.build(self.root)
        self.assertTrue(any(PARKVILLE in e and fragment in e for e in errors), errors)
        self.assertEqual(changed, [])
        self.assertEqual(self.snapshot(), before)

    def test_only_start(self):
        self.damaged(lambda t: t.replace(bjs.END, '', 1))

    def test_only_end(self):
        self.damaged(lambda t: t.replace(bjs.START, '', 1))

    def test_end_before_start(self):
        def swap(t):
            return t.replace(bjs.START, '@@S@@').replace(bjs.END, bjs.START).replace('@@S@@', bjs.END)
        self.damaged(swap)

    def test_two_pairs(self):
        self.damaged(lambda t: t.replace(bjs.END, bjs.END + '\n' + bjs.START + bjs.END, 1))

    def test_damaged_markers_with_zero_jobs_still_reported(self):
        page = self.root / PARKVILLE
        page.write_text(page.read_text().replace('<section class="cta-band"', bjs.START + '<section class="cta-band"', 1))
        errors, changed = bjs.build(self.root)
        self.assertTrue(any(PARKVILLE in e for e in errors))
        self.assertEqual(changed, [])


class FilesAndLineEndings(Base):
    def to_crlf(self, rel):
        p = self.root / rel
        p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))

    def test_crlf_preserved(self):
        for rel in ('sitemap.xml', PARKVILLE):
            self.to_crlf(rel)
        crlf = {rel: self.raw(rel) for rel in ('sitemap.xml', PARKVILLE)}
        self.add(K1)
        self.run_ok()
        for rel in ('sitemap.xml', PARKVILLE):
            data = self.raw(rel)
            self.assertEqual(data.count(b'\n'), data.count(b'\r\n'), rel)
        sm = self.raw('sitemap.xml')
        for line in crlf['sitemap.xml'].split(b'\r\n'):
            self.assertIn(line, sm)
        self.assertEqual(bjs.BLOCK_LINE_RE.sub('', self.raw(PARKVILLE).decode()).encode(), crlf[PARKVILLE])
        (self.root / 'jobs' / K1).unlink()
        self.run_ok()
        for rel, data in crlf.items():
            self.assertEqual(self.raw(rel), data)

    def test_one_line_sitemap(self):
        p = self.root / 'sitemap.xml'
        p.write_text(p.read_text().replace('\n', ''))
        one = p.read_bytes()
        self.add(K1, K2)
        self.run_ok()
        sm = self.text('sitemap.xml')
        self.assertEqual(sm.count('\n'), 0)
        self.assertEqual(sm.count('<loc>https://projetkc.com/jobs/'), 4)   # hub, ZIP page, 2 jobs
        self.assertTrue(sm.endswith('</url></urlset>'))
        self.run_ok()
        (self.root / 'jobs' / K1).unlink()
        (self.root / 'jobs' / K2).unlink()
        self.run_ok()
        self.assertEqual(self.raw('sitemap.xml'), one)

    def test_urlset_on_last_url_line(self):
        p = self.root / 'sitemap.xml'
        p.write_text(re.sub(r'</url>\s*</urlset>', '</url></urlset>', p.read_text()))
        self.add(K1)
        self.run_ok()
        self.assertIn(f'/jobs/{K1[:-5]}/', self.text('sitemap.xml'))
        self.assertTrue(self.text('sitemap.xml').rstrip().endswith('</urlset>'))

    def test_all_jobs_urls_are_owned_by_script(self):
        p = self.root / 'sitemap.xml'
        p.write_text(p.read_text().replace('</urlset>', '  <url><loc>https://projetkc.com/jobs/hand-added/</loc></url>\n</urlset>'))
        self.add(K1)
        self.run_ok()
        self.assertNotIn('hand-added', self.text('sitemap.xml'))

    def test_near_miss_job_files_are_errors(self):
        for name in ('x.JSON', 'y.Json', 'z.json.txt', 'notes.txt', 'job.jsn'):
            (self.root / 'jobs' / name).write_text('{}')
        (self.root / 'jobs' / '.gitkeep').write_text('')
        (self.root / 'jobs' / '.DS_Store').write_text('')
        (self.root / 'jobs' / 'some-generated-folder').mkdir()
        errors, changed = bjs.build(self.root)
        self.assertEqual(changed, [])
        self.assertEqual(len(errors), 5, errors)
        self.assertTrue(all('Rename' in e and '.json' in e for e in errors))

    def test_utf8_bom_accepted(self):
        (self.root / 'jobs' / K2).write_bytes(b'\xef\xbb\xbf' + (FIX / 'jobs' / K2).read_bytes())
        self.run_ok()

    def test_json_syntax_error_is_plain(self):
        text = (FIX / 'jobs' / K2).read_text().replace('"Testtech"', '“Testtech”')
        (self.root / 'jobs' / K2).write_text(text)
        errors, _ = bjs.build(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn(K2, errors[0])
        self.assertRegex(errors[0], r'line \d+')
        self.assertIn('curly quotes', errors[0])
        self.assertIn('comma after the last item', errors[0])
        self.assertIn('line break inside quoted text', errors[0])
        (self.root / 'jobs' / K2).write_text('{"a": 1,}')
        self.assertIn('line 1', bjs.build(self.root)[0][0])


class Escaping(Base):
    PAYLOAD = 'A <script>alert(1)</script> "q" & \'s\' </script> ok'

    def test_every_text_field_is_escaped(self):
        self.add(K1)
        multi = 'Line one <b>x</b>\nLine "two" & more </script><script>bad()</script> end   done'
        self.edit(K1, headline='A <b>"x"</b> & </script> ok', found=multi, done=multi, result=multi, property=self.PAYLOAD,
                  photos=self.photo(alt='Alt <script>x</script> "q" &   end'),
                  review={'text': multi, 'name': 'N <i>"q"</i> & Z'})
        self.run_ok()
        html = self.text(f'jobs/{K1[:-5]}/index.html')
        self.assertNotIn('<script>alert', html)
        self.assertNotIn('<script>bad', html)
        self.assertNotIn('<b>', html)
        self.assertNotIn('<i>', html)
        self.assertNotIn(' ', html.split('</head>')[0])      # JSON-LD and meta
        self.assertEqual(html.count('<script'), html.count('</script>'))
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('&quot;q&quot;', html)
        self.assertIn('&amp;', html)
        graph = self.ld(html)          # still valid JSON
        article = next(n for n in graph if n['@type'] == 'Article')
        self.assertIn('<b>"x"</b>', article['headline'])
        for tag in re.findall(r'<(?:title|meta)[^>]*>', html):
            self.assertNotIn('<script', tag)
        title = re.search(r'<title>(.*?)</title>', html).group(1)
        self.assertNotIn('<', title)
        desc = re.search(r'<meta name="description" content="(.*?)">', html).group(1)
        self.assertNotIn('<', desc)
        self.assertNotIn('"', desc)
        # hub, zip and city card escape the headline too
        self.add(K2)
        self.edit(K2, headline='B <b>"y"</b> & </script> ok')
        self.run_ok()
        for rel in ('jobs/index.html', 'jobs/zip-64152/index.html', PARKVILLE):
            page = self.text(rel)
            self.assertNotIn('<b>"x"', page)
            self.assertNotIn('</script> ok', page)


class PathSafety(Base):
    def test_bad_photo_file_names(self):
        for bad in ('../../index.html', '/etc/passwd', 'a/b.jpg', 'a\\b.jpg', 'My Photo.jpg', 'IMG.JPG', '.hidden.jpg',
                    'name.jpg.exe', 'photo.gif', '..', 'a:b.jpg', 'x%2e.jpg', '\u00e9.jpg', ''):
            self.edit(K1, photos=self.photo(file=bad))
            before = self.snapshot()
            errors, changed = bjs.build(self.root)
            self.assertTrue(any('photo 1' in e for e in errors), (bad, errors))
            self.assertEqual(changed, [])
            self.assertEqual(self.snapshot(), before)

    def test_photo_file_name_rule_message(self):
        self.add(K1)
        self.rejected(K1, 'may only use lowercase letters, numbers, dot, hyphen and underscore', photos=self.photo(file='Bad Name.jpg'))

    def test_photo_extension_rule(self):
        self.add(K1)
        self.rejected(K1, 'must end in .jpg', photos=self.photo(file='test-after.gif'))

    def test_job_file_name_slug_rules(self):
        base = json.loads((FIX / 'jobs' / K2).read_text())
        for bad in ('2026-11-05-parkville-Bad.json', '2026-11-05-parkville-.json', '2026-11-05-parkville-a b.json',
                    '2026-11-05-parkville-a..b.json', '..json', '2026-11-05-parkville-a_b.json',
                    '2026-11-05-olathe-wrong-town.json', '2026-11-06-parkville-wrong-date.json', 'x.json',
                    '2026-11-05-parkville-a%2fb.json'):
            (self.root / 'jobs' / bad).write_text(json.dumps(base))
        errors, changed = bjs.build(self.root)
        self.assertEqual(changed, [])
        flagged = {e.split(':')[0] for e in errors}
        self.assertTrue(all(any(n in e for e in errors) for n in ('Bad', 'a b', 'a..b', 'a_b', 'wrong-town', 'wrong-date', 'a%2fb', '..json', 'x.json')), errors)
        self.assertGreaterEqual(len(flagged), 8)

    def test_generated_paths_stay_inside_jobs(self):
        self.add(K1, K2, K3)
        self.run_ok()
        for p in self.root.rglob('index.html'):
            self.assertTrue(p.resolve().is_relative_to(self.root.resolve()))
        self.assertEqual(sorted(p.name for p in (self.root / 'jobs').iterdir() if p.is_dir()),
                         sorted([K1[:-5], K2[:-5], K3[:-5], 'zip-64152']))


class Rejects(Base):
    def test_address(self):
        self.rejected(K1, 'street address', found='Grease at 1234 Main Street caused the backup.')

    def test_address_short_form(self):
        self.rejected(K1, 'street address', done='Jetted the line at 55 Oak Ave.')

    def test_phone(self):
        self.rejected(K1, 'phone number', done='Customer called us from 816-555-0123.')

    def test_email(self):
        self.rejected(K1, 'email', found='Customer is reachable at person@example.com.')

    def test_privacy_in_headline_result_property(self):
        self.rejected(K1, 'headline: looks like', headline='Cleared line at 4521 Maple')
        self.rejected(K1, 'result: looks like', result='Call 816-555-0123 for details.')
        self.rejected(K1, 'property: looks like', property='house at 55 Oak Ave')

    def test_privacy_in_alt(self):
        self.rejected(K1, 'street address', photos=self.photo(alt='Cleanout at 77 Elm Road'))

    def test_privacy_in_review_text_and_name(self):
        self.rejected(K1, 'review text: looks like a phone number', review={'text': 'Call me at 816-555-0123 anytime', 'name': 'Pat R.'})
        self.rejected(K1, 'review text: looks like an email', review={'text': 'Write a@b.com for a reference', 'name': 'Pat R.'})
        self.rejected(K1, 'review name: looks like a street address', review={'text': 'Great work by the crew', 'name': 'Pat at 4521 Maple'})
        self.rejected(K1, 'review name: looks like an email', review={'text': 'Great work by the crew', 'name': 'pat[at]gmail'})

    def test_privacy_message_quotes_text_and_says_reword(self):
        errors = self.rejected(K1, 'street address', found='We went to 4521 Maple for this.')
        e = next(x for x in errors if 'found' in x)
        self.assertIn('"4521 Maple"', e)
        self.assertIn('Reword this', e)

    def test_unknown_town(self):
        self.rejected(K1, 'unknown town', town='Atlantis')

    def test_town_folder_derived_from_repo(self):
        shutil.rmtree(self.root / 'drain-cleaning-parkville')
        self.rejected(K1, 'unknown town')

    def test_wrong_state(self):
        self.rejected(K1, 'does not match', state='KS')

    def test_unknown_service(self):
        self.rejected(K1, 'unknown service', service='plumbing')

    def test_missing_photo(self):
        self.rejected(K1, 'file not found', photos=self.photo(file='nope.jpg'))

    def test_photo_without_alt(self):
        self.rejected(K1, 'alt text is required', photos=self.photo(alt=''))
        self.rejected(K1, 'alt text is required', photos=self.photo(alt='   '))

    def test_bad_date(self):
        self.rejected(K1, 'bad date', date='2026-13-45')

    def test_future_date(self):
        self.rejected(K1, 'in the future', date='2999-01-01')

    def test_bad_zip(self):
        self.rejected(K1, 'zip must be 5 digits', zip='6415')

    def test_zip_must_fit_state(self):
        self.rejected(K1, 'does not fit MO', zip='66061')
        self.rejected(K3, 'does not fit KS', zip='64152')
        self.edit(K3, zip='66061')
        for ok in ('63101', '65999'):
            self.edit(K1, zip=ok)
            self.assertEqual(bjs.build(self.root)[0], [])
        self.edit(K3, zip='67001')
        self.assertEqual(bjs.build(self.root)[0], [])

    def test_missing_required(self):
        self.rejected(K1, 'missing required field "found"', found=None)
        self.rejected(K1, 'missing required field "headline"', headline=None)

    def test_whitespace_only_and_symbol_only_fields(self):
        for field in ('found', 'done', 'headline'):
            for bad in ('   ', '...', '?', '\n\t ', 'a1 !!'):
                self.rejected(K1, field, **{field: bad})
        self.rejected(K1, '"result" must contain real words', result='...')
        self.rejected(K1, '"property" must contain real words', property='  ?  ')
        self.rejected(K1, '"review" must have real', review={'text': '...', 'name': 'Pat R.'})
        self.rejected(K1, '"review" must have real', review={'text': 'Great work by the crew', 'name': '  '})

    def test_no_empty_sections_or_description(self):
        self.add(K1)
        self.edit(K1, found='   .   ', done='Cleaned it up.')
        errors, _ = bjs.build(self.root)
        self.assertTrue(errors)
        self.edit(K1, found='...Roots were in the line.', done='?? Cleared the roots.')
        self.run_ok()
        html = self.text(f'jobs/{K1[:-5]}/index.html')
        desc = re.search(r'<meta name="description" content="(.*?)">', html).group(1)
        self.assertEqual(desc, 'Roots were in the line. Cleared the roots.')
        self.assertNotIn('<p></p>', html)

    def test_headline_length(self):
        for bad in ('x' * 11, 'Short one', 'y' * 46):
            self.rejected(K1, '"headline" must be 12 to 45', headline=bad)
        for ok in ('z' * 12, 'w' * 45):
            self.edit(K1, headline=ok)
            self.assertEqual(bjs.build(self.root)[0], [])

    def test_tech_rules(self):
        self.rejected(K1, 'one first name', tech='Test Tech')
        for bad in ('Matt/Joe', '55-Oak-Ave', 'Matt2', 'Matt.', 'Matt,Joe', '-Matt', "Matt'", '<b>', ''):
            self.edit(K1, tech=bad)
            self.assertNotEqual(bjs.build(self.root)[0], [], bad)
        for ok in ("O'Brien", 'Mary-Ann', 'José', 'Matt'):
            self.edit(K1, tech=ok)
            self.assertEqual(bjs.build(self.root)[0], [], ok)

    def test_bad_stage(self):
        self.rejected(K1, 'stage must be', photos=self.photo(stage='during'))

    def test_photo_file_name_privacy(self):
        shutil.copy(self.root / 'media/jobs/test-after.webp', self.root / 'media/jobs/4521-maple-ave-before.webp')
        shutil.copy(self.root / 'media/jobs/test-after.webp', self.root / 'media/jobs/816-555-0123.webp')
        shutil.copy(self.root / 'media/jobs/test-after.webp', self.root / 'media/jobs/name-at-gmail-dot-com.webp')
        e = self.rejected(K1, 'file name "4521-maple-ave-before.webp" looks like a street address', photos=self.photo(file='4521-maple-ave-before.webp'))
        self.assertIn('Reword this', e[0])
        self.rejected(K1, 'looks like a phone number', photos=self.photo(file='816-555-0123.webp'))
        self.rejected(K1, 'looks like an email', photos=self.photo(file='name-at-gmail-dot-com.webp'))
        # ordinary camera and descriptive names are fine
        for ok in ('img_1234.jpg', 'parkville-kitchen-2026-before.jpg'):
            shutil.copy(FIX / 'media/jobs/test-before.jpg', self.root / 'media/jobs' / ok)
            self.edit(K1, photos=self.photo(file=ok))
            self.assertEqual(bjs.build(self.root)[0], [], ok)

    def test_photo_too_wide(self):
        wide = (b'\x89PNG\r\n\x1a\n' + b'\x00\x00\x00\rIHDR' + (2500).to_bytes(4, 'big') + (100).to_bytes(4, 'big') + b'\x08\x02\x00\x00\x00')
        (self.root / 'media/jobs/wide.png').write_bytes(wide)
        self.rejected(K1, 'resize it to 2000 px', photos=self.photo(file='wide.png'))
        ok = wide.replace((2500).to_bytes(4, 'big'), (2000).to_bytes(4, 'big'), 1)
        (self.root / 'media/jobs/wide.png').write_bytes(ok)
        self.edit(K1, photos=self.photo(file='wide.png'))
        self.assertEqual(bjs.build(self.root)[0], [])

    def test_photo_too_big(self):
        data = (FIX / 'media/jobs/test-before.jpg').read_bytes() + b'\x00' * (1536 * 1024)
        (self.root / 'media/jobs/big.jpg').write_bytes(data)
        self.rejected(K1, 'resize or compress it to 1.5 MB', photos=self.photo(file='big.jpg'))

    def test_photo_with_gps_rejected(self):
        for name in ('test-gps.jpg', 'test-gps.webp'):
            errors = self.rejected(K1, 'contains the location where it was taken', photos=self.photo(file=name))
            self.assertIn('must be removed before it is published', errors[0])

    def test_gps_detection(self):
        media = FIX / 'media/jobs'
        self.assertTrue(bjs.has_gps(media / 'test-gps.jpg'))
        self.assertTrue(bjs.has_gps(media / 'test-gps.webp'))
        for name in ('test-before.jpg', 'test-after.webp', 'test-other.png'):
            self.assertFalse(bjs.has_gps(media / name))

    def test_lists_every_problem(self):
        self.edit(K1, tech='Two Words', zip='1', service='nope')
        self.edit(K3, town='Atlantis')
        errors, _ = bjs.build(self.root)
        self.assertGreaterEqual(len(errors), 4)
        self.assertTrue(any(K1 in e for e in errors) and any(K3 in e for e in errors))

    def test_cli_exit_code(self):
        self.edit(K1, tech='Two Words')
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(bjs.main(['--root', str(self.root)]), 1)


class PrivacyTables(unittest.TestCase):
    def test_should_pass(self):
        for text in PRIVACY_PASS:
            self.assertEqual(bjs.scan_private(text, TOWN_NAMES), [], text)

    def test_should_be_rejected(self):
        for text in PRIVACY_REJECT:
            self.assertNotEqual(bjs.scan_private(text, TOWN_NAMES), [], text)

    def test_town_names_are_not_street_names(self):
        self.assertEqual(bjs.scan_private('worked 250 North Kansas City homes', TOWN_NAMES), [])
        self.assertNotEqual(bjs.scan_private('123 Oak', TOWN_NAMES), [])


class ImageSize(unittest.TestCase):
    def test_formats(self):
        d = FIX / 'media' / 'jobs'
        self.assertEqual(tuple(bjs.image_size(d / 'test-before.jpg')), (64, 48))
        self.assertEqual(tuple(bjs.image_size(d / 'test-after.webp')), (80, 60))
        self.assertEqual(tuple(bjs.image_size(d / 'test-other.png')), (32, 24))


if __name__ == '__main__':
    unittest.main()
