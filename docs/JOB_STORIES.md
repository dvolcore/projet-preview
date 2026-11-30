# Job stories: how to add a finished job to the website

Every finished job can become a short public page for that service and town. You write one small file per job. A script turns the files into web pages. The pages contain only what you wrote, plus the Pro Jet header, footer and phone number.

## Add a job

1. Prepare the photos (see "Photos" below) and put them in `media/jobs/`.
2. Make a file in `jobs/` named `YYYY-MM-DD-town-short-name.json`, for example `jobs/2026-11-02-parkville-kitchen-line.json`. The town part is the file-name part of the town: run `python3 scripts/build_job_stories.py --list-towns` to see every town and its file-name part. Examples: Parkville is `parkville`, Lee's Summit is `lees-summit`, Kansas City is `kansas-city-mo`, North Kansas City is `north-kansas-city`. The file name must end in lowercase `.json`; `.JSON`, `.json.txt` and `.txt` files are reported as errors, not skipped.
3. Fill in the fields below.
4. Run the script (from any folder):

   ```
   python3 scripts/build_job_stories.py
   ```

5. If it prints a list of problems, fix them and run it again. When there are problems, nothing is written. When it works, it lists the files it changed.
6. Review the new pages, then commit and publish as usual.

Running it again with no changes does nothing. To remove a job, delete its JSON file and run the script again; its page is removed.

## The fields

| Field | Required | What to write |
| --- | --- | --- |
| `date` | yes | Day the job was done, `YYYY-MM-DD`. Not in the future |
| `town` | yes | Must match an existing city page, for example `Parkville` |
| `state` | yes | `MO` or `KS`, matching the town |
| `zip` | yes | Five digits. Missouri ZIPs start 63, 64 or 65. Kansas ZIPs start 66 or 67 |
| `service` | yes | One of: `drain-cleaning`, `hydro-jetting`, `camera-inspection`, `sewer-line-cleaning`, `sewer-repair`, `emergency-drain-service`, `commercial` |
| `headline` | yes | A short plain summary, 12 to 45 characters, written by a person. It is the page title, the heading and the label on the list pages. Example: `Grease-packed kitchen line jetted` |
| `property` | no | For example `house` or `restaurant` |
| `found` | yes | What was wrong, in the crew's words. A new line starts a new paragraph |
| `done` | yes | What was done |
| `result` | no | How it turned out |
| `tech` | yes | First name only: one word, letters only |
| `photos` | yes | A list. Use `[]` for none. Each photo needs `file` (name in `media/jobs/`), `alt` (a plain description of what the picture shows) and `stage` (`before`, `after` or `other`) |
| `review` | no | `text` and `name` of a customer quote. Use a first name and last initial |

Every text field needs real words (at least 3 letters). Blank or punctuation-only fields are refused.

Example:

```json
{
  "date": "2026-11-02",
  "town": "Parkville",
  "state": "MO",
  "zip": "64152",
  "service": "hydro-jetting",
  "headline": "Grease-packed kitchen line jetted",
  "property": "house",
  "found": "The kitchen line was packed with grease and draining slowly.",
  "done": "Jetted the line, then ran the camera to check it.",
  "result": "The line drains freely.",
  "tech": "Matt",
  "photos": [
    {"file": "parkville-kitchen-before.jpg", "alt": "Grease built up inside the cleanout before jetting", "stage": "before"},
    {"file": "parkville-kitchen-after.jpg", "alt": "The same cleanout after jetting", "stage": "after"}
  ],
  "review": {"text": "Quick and clean.", "name": "Pat R."}
}
```

### Common JSON mistakes

JSON is picky. The script tells you the file and line, but these cause most errors:

- Use straight quotes `"`, never curly quotes (word processors and phones swap them in). Edit the file in a plain text editor.
- No comma after the last item in a list or a group.
- No line break inside quoted text. To start a new paragraph in `found`, `done` or `result`, write `\n` inside the quotes.
- Every `{` and `[` needs its closing `}` and `]`.

## Photos

- Resize first: at most 2000 pixels wide and 1.5 MB. The script refuses bigger photos.
- File names: lowercase letters, numbers, dot, hyphen or underscore only, ending in `.jpg`, `.jpeg`, `.png` or `.webp`. No spaces, capitals or folders. Do not put an address or phone number in a file name.
- Phone photos carry the place they were taken (GPS location) inside the file. The script refuses any JPEG, WebP or PNG that has it, until the location is removed.
- macOS has no built-in command that removes it (the built-in `sips` tool cannot). Two ways that work:
  - Install ImageMagick once with `brew install imagemagick`, then run `magick photo.jpg -strip -resize "2000x>" clean.jpg`. This removes the location and all other embedded data, and shrinks anything wider than 2000 pixels. This was checked on a test photo that had a GPS tag (JPEG and WebP). It was not checked on a real phone photo.
  - In the Preview app: Tools, Show Inspector, the GPS tab, Remove Location Info, then save. This was not tested here.
- Before adding a photo, also look at it: no house numbers, street signs, license plates, faces, paperwork or mail.

## What gets made

- A page for each job at `/jobs/<file-name>/`.
- A list of all jobs at `/jobs/`, by town and by service, newest first. It exists only while at least one job exists.
- A page for a ZIP code at `/jobs/zip-<zip>/` once two or more jobs share that ZIP.
- A "Recent work in <Town>" block with the newest three jobs on that town's city page, between the `JOBS:START` and `JOBS:END` marks. The first job for a town adds this block to that town's page; towns with no jobs are not touched. Do not edit between the marks by hand; the script rewrites it. When a town's last job is removed, its page goes back to exactly what it was. If a page ends up with only one of the two marks, or more than one pair, the script stops and names the file.
- Entries in `sitemap.xml`. Every `https://projetkc.com/jobs/` address in the sitemap belongs to this script: it adds them and removes them, so do not add or edit those lines by hand.

With no job files the script changes nothing.

## Privacy rules

These pages are public. The script refuses the job, quotes the text it matched, and says to reword it, if any text field (headline, found, done, result, property, photo descriptions, photo file names, review text and name) looks like:

- a street address: a house number with a street name (`4521 Maple`, `200 W 47th St`), a street name with Rd, St, Ave, Blvd, Dr, Ln, Ct, Pkwy or Hwy, or "corner of"
- a phone number
- an email address, including spelled-out forms like `name at gmail dot com`

Ordinary measurements such as `4 inch`, `30 ft`, `4000 PSI` or `built in 1962` are fine.

The script cannot see inside photos, and it cannot catch everything. For example, a street name written with no number and no Rd or St, or a customer's full name, can slip through. Read each file before publishing.
