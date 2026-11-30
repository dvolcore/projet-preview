# Job stories: how to add a finished job to the website

Every finished job can become a short public page for that service and town. You write one small file per job. A script turns the files into web pages. The pages contain only what you wrote, plus the Pro Jet header, footer and phone number.

## Add a job

1. Put the job photos in `media/jobs/` (JPG, PNG or WebP).
2. Make a file in `jobs/` named `YYYY-MM-DD-town-short-name.json`, for example `jobs/2026-11-02-parkville-kitchen-line.json`. The town part must match the city page folder, such as `parkville` or `lees-summit`.
3. Fill in the fields below.
4. Run the script from the main folder of the site:

   ```
   python3 scripts/build_job_stories.py
   ```

5. If it prints a list of problems, fix them and run it again. When there are problems, nothing is written. When it works, it lists the files it changed.
6. Review the new pages, then commit and publish as usual.

Running it again with no new jobs changes nothing. To remove a job, delete its JSON file and run the script again; its page is removed.

## The fields

| Field | Required | What to write |
| --- | --- | --- |
| `date` | yes | Day the job was done, `YYYY-MM-DD` |
| `town` | yes | Must match an existing city page, for example `Parkville` |
| `state` | yes | `MO` or `KS`, matching the town |
| `zip` | yes | Five digits |
| `service` | yes | One of: `drain-cleaning`, `hydro-jetting`, `camera-inspection`, `sewer-line-cleaning`, `sewer-repair`, `emergency-drain-service`, `commercial` |
| `property` | no | For example `house` or `restaurant` |
| `found` | yes | What was wrong, in the crew's words. The first sentence becomes the page title, so make it a clear one |
| `done` | yes | What was done |
| `result` | no | How it turned out |
| `tech` | yes | First name only, one word |
| `photos` | yes | A list. Use `[]` for none. Each photo needs `file` (name in `media/jobs/`), `alt` (a plain description of what the picture shows) and `stage` (`before`, `after` or `other`) |
| `review` | no | `text` and `name` of a customer quote. Use a first name and last initial |

Example:

```json
{
  "date": "2026-11-02",
  "town": "Parkville",
  "state": "MO",
  "zip": "64152",
  "service": "hydro-jetting",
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

## What gets made

- A page for each job at `/jobs/<file-name>/`.
- A list of all jobs at `/jobs/`, by town and by service, newest first. It exists only while at least one job exists.
- A page for a ZIP code at `/jobs/zip-<zip>/` once two or more jobs share that ZIP.
- A "Recent work in <Town>" block with the newest three jobs on that town's city page, between the `JOBS:START` and `JOBS:END` marks. Do not edit between those marks by hand; the script rewrites it.
- The new page addresses added to `sitemap.xml`.

With no job files the script changes nothing.

## Privacy rules

These pages are public. The script refuses the job, and lists the reason, if any text field (including photo descriptions and the review) contains:

- a street address (a number followed by a street word such as Street, Ave, Road, Drive, Lane)
- a phone number
- an email address

It also refuses a `tech` with more than one word, a photo file that is not in `media/jobs/`, a photo with no description, an unknown town or service, a bad date or ZIP, and any missing required field.

The script cannot see inside photos. Before adding one, check that it shows no house numbers, street signs, license plates, faces, paperwork or mail. Do not name the customer except the first name and last initial on a review they agreed to share.
