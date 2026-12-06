# FoundryReach

A founder-discovery and thoughtful outreach workspace focused on India's startup ecosystem.

## Live Demo

🚀 **[View FoundryReach](https://foundryreach.onrender.com/)**

## What I built

- Editable professional profile with skills, interests, experience, target roles, preferred sectors, preferred locations and preferred company stages
- PDF/TXT/Markdown CV text extraction with reviewable education, work-history, project, achievement, skill, interest and role signals
- A CV-based preview of relevant individual founders before profile changes are saved
- A curated research sample of **55 Indian startups, 131 founder records and 129 distinct founder names**
- Individual founder discovery, searchable by person, company, sector and city
- Individual founder profile views with company context, a set of source-backed public founder summaries, source references and public LinkedIn people-search links
- Two-stage founder matching: hard eligibility filters for preferred sectors, locations and company stages, followed by an explainable 100-point weighted ranking
- Profile-grounded, editable email suggestions addressed to the selected founder
- Explicit approval and draft-saving workflow
- Founder-level outreach tracking with distinct Draft ready, Approved, Opened in Gmail, manually confirmed Sent, Test sent, Replied, Follow-up and Closed states
- Restricted self-test email sending; real-founder sending is disabled for the assignment
- FastAPI backend, SQLite persistence and a responsive browser interface
- No paid AI API dependency or API keys

## Run locally

```bash
python -m venv .venv
# Windows
.venv\\Scripts\\activate
# macOS/Linux
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000.

## Eligibility filtering and weighted ranking

FoundryReach first applies the user’s explicit eligibility constraints. If preferred sectors, locations or company stages are supplied, a startup must satisfy every populated constraint to appear in founder discovery. Leaving a constraint blank means that dimension is unrestricted. Target roles remain a relevance signal rather than a hard exclusion, so a user does not accidentally lose a potentially useful founder because a company description lacks a role keyword.

Eligible founders are then ranked on a 100-point scale: technical skills (30), relevant experience (25), interests and sector fit (20), target-role alignment (15), and professional-context alignment (10). The API returns the component breakdown, matched signals and human-readable reasons with each result. Scores are heuristic prioritisation signals, not predictions of hiring likelihood or evidence of an open vacancy.

## CV and matching workflow

1. Upload a text-based PDF, TXT or Markdown CV in **My profile**.
2. FoundryReach extracts selectable text and identifies supported skills, interests and role phrases, plus content under clearly labelled Education, Experience, Projects and Achievements sections. It only proposes past employers when a company name is explicitly present in an experience line.
3. The interface previews the extracted sections and founders ranked against the temporary CV-derived profile before saving.
4. Review and edit the suggested profile fields, including education, experience, previous companies, projects and achievements, then save the profile to make the ranking persistent.
5. Open an individual founder profile to review the company context, source, matching reasons and public profile search.
6. Generate an email suggestion, edit it, and explicitly approve/save it.
7. Approve the edited draft to open a prefilled Gmail compose window; the app does not send it. After sending manually, the user can explicitly mark it Sent in the tracker. The only direct send path in the app is a test message to the exact `TEST_RECIPIENT` configured by the operator.

The draft generator is deterministic and profile-grounded; it does not call a hosted generative-AI service. This keeps the application free to run and avoids inventing biographical facts. Drafts should always be reviewed and edited by the user.

## Dataset and research notes

The included dataset is a manually curated research sample, not a live or verified contact database. Founder/company associations and company context were cross-referenced against public startup directories and published entrepreneur lists. Each startup record contains a source URL. Sources include Startup.Talk's India startup directory and the IDFC FIRST–Hurun entrepreneur report. Public directory information can become stale; reconfirm a person's current role from the company's own site or a current professional profile before contacting them.

LinkedIn is not scraped. The app creates a LinkedIn people-search URL for the founder's name; it does not claim that the result is a verified profile. The founder view includes a small set of public founder summaries drawn from the Build in India founder directory. For the remaining records, it separates the sourced founder-company association from prior employers, education or career chronology that has not been independently verified. The dataset intentionally contains no guessed personal email addresses or phone numbers.

## Email safety

The application does not send outreach to real founders. The test-send endpoint accepts only the exact address configured in `TEST_RECIPIENT`; SMTP credentials are read from environment variables and must never be committed to the repository. Drafting and tracking work without SMTP configuration.

## Tests

```bash
python -m pytest -q
```

The test suite covers API health, profile persistence, startup matching, founder discovery, founder-specific draft generation and saving, outreach status updates including manual Sent confirmation, dashboard counts, structured CV section extraction, and the configured test-send restriction.

## Project structure

```text
prooffounder/
├── app/
│   └── main.py
├── data/
│   └── startups.json
|   └── founder_contacts.json
├── static/
│   ├── index.html
│   ├── app.js
│   └── styles.css
├── tests/
│   └── test_app.py
├── requirements.txt
└── README.md
```

## Approve and open in Gmail

Founder email addresses are not included unless they have been independently sourced and verified; the sample dataset does not invent or infer addresses. Open a founder profile, generate and edit the personalised draft, enter a verified work email address, and select **Approve & open Gmail**. FoundryReach saves the approved subject and body to the outreach tracker, then opens a pre-filled Gmail compose window. The user reviews the recipient and message and manually presses **Send**. No Gmail API, OAuth flow, SMTP credentials, or automatic sending is used for this workflow. If the browser blocks a new window, the app falls back to the device's configured mail handler using a `mailto:` link.
