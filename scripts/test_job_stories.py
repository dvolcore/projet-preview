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

    def ld(self, html):
        m = re.search(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', html, re.S)
        return json.loads(m.group(1))['@graph']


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
        title = re.search(r'<title>(.*?)</title>', html).group(1)
        self.assertTrue(title.startswith('Hydro Jetting in Parkville, MO: '), title)
        self.assertTrue(title.endswith(' | Pro Jet'))
        self.assertLessEqual(len(title), 66)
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
        self.assertIn('/jobs/zip-64152/', self.text('sitemap.xml'))
        self.assertIn('href="/jobs/zip-64152/"', self.text(f'jobs/{K1[:-5]}/index.html'))
        (self.root / 'jobs' / K2).unlink()
        self.run_ok()
        self.assertFalse((self.root / 'jobs/zip-64152').exists())
        self.assertNotIn('/jobs/zip-', self.text('sitemap.xml'))

    def test_city_block_inserted_replaced_not_duplicated(self):
        self.add(K1)
        self.run_ok()
        city = self.text('drain-cleaning-parkville/index.html')
        self.assertEqual(city.count(bjs.START), 1)
        self.assertEqual(city.count(bjs.END), 1)
        self.assertIn('Recent work in Parkville', city)
        self.assertIn(f'/jobs/{K1[:-5]}/', city)
        self.assertLess(city.index(bjs.END), city.index('<section class="cta-band"'))
        self.add(K2)
        self.run_ok()
        city = self.text('drain-cleaning-parkville/index.html')
        self.assertEqual(city.count(bjs.START), 1)
        self.assertEqual(city.count('Recent work in Parkville'), 1)
        self.assertIn(f'/jobs/{K2[:-5]}/', city)
        olathe = self.text('drain-cleaning-olathe/index.html')
        self.assertIn(bjs.START + bjs.END, olathe)   # town with no jobs: empty markers

    def test_city_block_shows_newest_three(self):
        self.add(K1, K2)
        extra = json.loads((FIX / 'jobs' / K1).read_text())
        for i, day in enumerate(('2026-11-08', '2026-11-09'), 1):
            extra['date'] = day
            (self.root / 'jobs' / f'{day}-parkville-test-extra-{i}.json').write_text(json.dumps(extra))
        self.run_ok()
        city = self.text('drain-cleaning-parkville/index.html')
        block = city[city.index(bjs.START):city.index(bjs.END)]
        self.assertEqual(block.count('<li>'), 3)
        self.assertNotIn(K1[:-5], block)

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
        # removing the jobs puts the sitemap back exactly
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
        self.assertNotIn(bjs.START, self.text('drain-cleaning-parkville/index.html'))

    def test_out_option_leaves_root_untouched(self):
        self.add(K1)
        before = self.snapshot()
        out = self.root.parent / (self.root.name + '-out')
        self.addCleanup(shutil.rmtree, out, True)
        errors, changed = bjs.build(self.root, out)
        self.assertEqual(errors, [])
        self.assertEqual(self.snapshot(), before)
        self.assertTrue((out / 'jobs' / K1[:-5] / 'index.html').is_file())
        self.assertIn(bjs.START, (out / 'drain-cleaning-parkville/index.html').read_text())


class Rejects(Base):
    def rejected(self, name, fragment, **changes):
        self.edit(name, **changes)
        before = self.snapshot()
        errors, changed = bjs.build(self.root)
        self.assertTrue(any(fragment in e for e in errors), errors)
        self.assertEqual(changed, [])
        self.assertEqual(self.snapshot(), before)  # nothing written

    def test_address(self):
        self.rejected(K1, 'street address', found='Grease at 1234 Main Street caused the backup.')

    def test_address_short_form(self):
        self.rejected(K1, 'street address', done='Jetted the line at 55 Oak Ave.')

    def test_phone(self):
        self.rejected(K1, 'phone number', done='Customer called us from 816-555-0123.')

    def test_email(self):
        self.rejected(K1, 'email', found='Customer is reachable at person@example.com.')

    def test_privacy_in_alt_and_review(self):
        self.rejected(K1, 'street address', photos=[{'file': 'test-after.webp', 'alt': 'Cleanout at 77 Elm Road', 'stage': 'after'}])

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
        self.rejected(K1, 'file not found', photos=[{'file': 'nope.jpg', 'alt': 'Missing', 'stage': 'after'}])

    def test_photo_without_alt(self):
        self.rejected(K1, 'alt text is required', photos=[{'file': 'test-after.webp', 'alt': '', 'stage': 'after'}])

    def test_two_word_tech(self):
        self.rejected(K1, 'first name only', tech='Test Tech')

    def test_bad_date(self):
        self.rejected(K1, 'bad date', date='2026-13-45')

    def test_bad_zip(self):
        self.rejected(K1, 'zip must be 5 digits', zip='6415')

    def test_missing_required(self):
        self.rejected(K1, 'missing required field "found"', found=None)

    def test_lists_every_problem(self):
        self.edit(K1, tech='Two Words', zip='1', service='nope')
        self.edit(K3, town='Atlantis')
        errors, _ = bjs.build(self.root)
        self.assertGreaterEqual(len(errors), 4)
        self.assertTrue(any(K1 in e for e in errors) and any(K3 in e for e in errors))

    def test_cli_exit_code(self):
        self.edit(K1, tech='Two Words')
        self.assertEqual(bjs.main(['--root', str(self.root)]), 1)


class ImageSize(unittest.TestCase):
    def test_formats(self):
        d = FIX / 'media' / 'jobs'
        self.assertEqual(tuple(bjs.image_size(d / 'test-before.jpg')), (64, 48))
        self.assertEqual(tuple(bjs.image_size(d / 'test-after.webp')), (80, 60))
        self.assertEqual(tuple(bjs.image_size(d / 'test-other.png')), (32, 24))


if __name__ == '__main__':
    unittest.main()
