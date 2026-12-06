from __future__ import annotations

import json
import os
import re
import sqlite3
import smtplib
from urllib.parse import quote_plus
from email.message import EmailMessage
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("DATABASE_PATH", ROOT / "data" / "outreach.db"))
DATA_PATH = ROOT / "data" / "startups.json"
CONTACTS_PATH = ROOT / "data" / "founder_contacts.json"


# --------------------------------------------------
# PROFILE MODELS
# --------------------------------------------------

class ProfileInput(BaseModel):
    name: str = Field(default="", max_length=100)
    headline: str = Field(default="", max_length=180)
    education: str = Field(default="", max_length=180)
    experience: str = Field(default="", max_length=1200)

    past_companies: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)

    skills: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)

    preferred_sectors: list[str] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list)
    preferred_stages: list[str] = Field(default_factory=list)

    location: str = Field(default="", max_length=100)
    email: str = Field(default="", max_length=200)


class DraftInput(BaseModel):
    subject: str = Field(min_length=1, max_length=180)
    body: str = Field(min_length=1, max_length=5000)


class OutreachInput(BaseModel):
    status: str
    note: str = Field(default="", max_length=1000)


class TestSendInput(BaseModel):
    recipient: str
    subject: str
    body: str


# --------------------------------------------------
# APPLICATION INITIALISATION
# --------------------------------------------------

@asynccontextmanager
async def lifespan(application: FastAPI):
    initialise()
    yield


app = FastAPI(
    title="FoundryReach",
    version="1.0.0",
    description="A focused founder-outreach workspace for India's startup ecosystem.",
    lifespan=lifespan
)

app.mount(
    "/static",
    StaticFiles(directory=ROOT / "static"),
    name="static"
)


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    return db


def initialise() -> None:

    with connect() as db:

        db.executescript("""
        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            payload TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS outreach (
            startup_id TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'Not contacted',
            note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            draft_subject TEXT NOT NULL DEFAULT '',
            draft_body TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS founder_outreach (
            founder_id TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'Not contacted',
            note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            draft_subject TEXT NOT NULL DEFAULT '',
            draft_body TEXT NOT NULL DEFAULT ''
        );
        """)

        # Every fresh installation starts with an empty profile.
        db.execute(
            """
            INSERT OR IGNORE INTO profile(id, payload)
            VALUES(1, ?)
            """,
            (ProfileInput().model_dump_json(),)
        )

        # Reset only the original untouched demonstration profile.
        # Preserve any profile that the user has genuinely customised.

        row = db.execute(
            "SELECT payload FROM profile WHERE id=1"
        ).fetchone()

        if row:

            saved_profile = json.loads(row["payload"])

            old_demo_profile = {
                "name": "Shravani Kulkarni",
                "headline": "Computer Engineering graduate | Software and AI engineering",
                "education": "Computer Engineering",
                "experience": "Built full-stack and AI-enabled projects, including a neuro-rehabilitation platform and data-driven applications.",
                "past_companies": [],
                "projects": [],
                "achievements": [],
                "skills": [
                    "Python",
                    "JavaScript",
                    "TypeScript",
                    "React",
                    "Node.js",
                    "SQL",
                    "Machine Learning",
                    "OpenCV",
                    "TensorFlow"
                ],
                "interests": [
                    "AI",
                    "developer tools",
                    "healthtech",
                    "SaaS",
                    "backend engineering"
                ],
                "target_roles": [
                    "Software Engineer",
                    "Backend Engineer",
                    "AI Engineer"
                ],
                "preferred_sectors": [],
                "preferred_locations": [],
                "preferred_stages": [],
                "location": "India",
                "email": ""
            }

            if saved_profile == old_demo_profile:

                db.execute(
                    "UPDATE profile SET payload=? WHERE id=1",
                    (ProfileInput().model_dump_json(),)
                )

        startups = load_startups()

        for item in startups:

            db.execute(
                "INSERT OR IGNORE INTO outreach(startup_id) VALUES(?)",
                (item["id"],)
            )

            for founder in item.get("founders", []):

                db.execute(
                    """
                    INSERT OR IGNORE INTO founder_outreach(founder_id)
                    VALUES(?)
                    """,
                    (founder_key(item, founder),)
                )


def load_startups() -> list[dict[str, Any]]:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def load_founder_contacts() -> list[dict[str, Any]]:
    """Load optional founder/company contact records from JSON."""
    if not CONTACTS_PATH.exists():
        return []

    try:
        contacts = json.loads(
            CONTACTS_PATH.read_text(encoding="utf-8")
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {CONTACTS_PATH.name}: {exc}"
        ) from exc

    if not isinstance(contacts, list):
        raise ValueError(
            f"{CONTACTS_PATH.name} must contain a JSON array."
        )

    return [contact for contact in contacts if isinstance(contact, dict)]


def get_profile() -> dict[str, Any]:

    with connect() as db:

        row = db.execute(
            "SELECT payload FROM profile WHERE id=1"
        ).fetchone()

    return json.loads(row["payload"])


def profile_is_ready(profile: dict[str, Any]) -> bool:
    """
    A profile is ready when the user has supplied meaningful
    professional information.

    A name or email address alone is not sufficient.
    """

    return any([
        bool(profile.get("headline", "").strip()),
        bool(profile.get("education", "").strip()),
        bool(profile.get("experience", "").strip()),
        bool(profile.get("skills")),
        bool(profile.get("projects")),
        bool(profile.get("past_companies")),
        bool(profile.get("achievements")),
        bool(profile.get("interests")),
        bool(profile.get("target_roles"))
    ])


def require_profile() -> dict[str, Any]:

    profile = get_profile()

    if not profile_is_ready(profile):

        raise HTTPException(
            400,
            "Please upload your CV or complete and save your professional profile before proceeding."
        )

    return profile


# --------------------------------------------------
# PROFILE UTILITIES
# --------------------------------------------------

def normalise_terms(values: list[str]) -> set[str]:

    return {
        re.sub(
            r"[^a-z0-9+#.]",
            "",
            value.lower().strip()
        )
        for value in values
        if value.strip()
    }


def founder_key(
    startup: dict[str, Any],
    founder_name: str
) -> str:

    safe_company = re.sub(
        r"[^a-z0-9]+",
        "-",
        startup["id"].lower()
    ).strip("-")

    safe_name = re.sub(
        r"[^a-z0-9]+",
        "-",
        founder_name.lower()
    ).strip("-")

    return f"{safe_company}--{safe_name}"


# --------------------------------------------------
# ELIGIBILITY FILTERING AND WEIGHTED RANKING
# --------------------------------------------------

def rank_startup(
    startup: dict[str, Any],
    profile: dict[str, Any]
) -> dict[str, Any]:

    def terms(values: list[str]) -> set[str]:
        return normalise_terms(values)

    preferred_sectors = terms(
        profile.get("preferred_sectors", [])
    )

    preferred_locations = terms(
        profile.get("preferred_locations", [])
    )

    preferred_stages = terms(
        profile.get("preferred_stages", [])
    )

    sector = terms([startup.get("sector", "")])
    location = terms([startup.get("city", "")])
    stage = terms([startup.get("stage", "")])

    eligibility_reasons = []

    if preferred_sectors and not any(
        any(
            wanted in actual or actual in wanted
            for actual in sector
        )
        for wanted in preferred_sectors
    ):
        eligibility_reasons.append("Outside preferred sectors")

    if preferred_locations and not any(
        any(
            wanted in actual or actual in wanted
            for actual in location
        )
        for wanted in preferred_locations
    ):
        eligibility_reasons.append("Outside preferred locations")

    if preferred_stages and not any(
        any(
            wanted in actual or actual in wanted
            for actual in stage
        )
        for wanted in preferred_stages
    ):
        eligibility_reasons.append("Outside preferred company stages")

    skill_terms = terms(profile.get("skills", []))
    interest_terms = terms(profile.get("interests", []))
    role_terms = terms(profile.get("target_roles", []))

    company_terms = terms(
        startup.get("signals", []) +
        [
            startup.get("sector", ""),
            startup.get("description", "")
        ]
    )

    skill_hits = sorted(
        term for term in skill_terms
        if any(
            term in target or target in term
            for target in company_terms
        )
    )

    interest_hits = sorted(
        term for term in interest_terms
        if any(
            term in target or target in term
            for target in company_terms
        )
    )

    role_hits = sorted(
        term for term in role_terms
        if any(
            term in target or target in term
            for target in company_terms
        )
    )

    experience_text = " ".join([
        profile.get("headline", ""),
        profile.get("education", ""),
        profile.get("experience", ""),
        " ".join(profile.get("past_companies", [])),
        " ".join(profile.get("projects", [])),
        " ".join(profile.get("achievements", []))
    ]).lower()

    experience_hits = sorted({
        signal
        for signal in startup.get("signals", [])
        if len(signal) > 2 and signal.lower() in experience_text
    })

    professional_hits = sorted({
        term
        for term in skill_hits + role_hits
        if term in experience_text
    })

    # Existing weighted ranking preserved.
    # Skills: 30
    # Experience: 25
    # Interests: 20
    # Roles: 15
    # Professional alignment: 10

    skill_score = min(
        30,
        round(
            30 * len(skill_hits) /
            max(1, min(len(skill_terms), 5))
        )
    )

    experience_score = min(
        25,
        round(
            25 * len(experience_hits) /
            max(1, min(len(startup.get("signals", [])), 5))
        )
    )

    interest_score = min(
        20,
        round(
            20 * len(interest_hits) /
            max(1, min(len(interest_terms), 4))
        )
    )

    role_score = min(
        15,
        round(
            15 * len(role_hits) /
            max(1, min(len(role_terms), 3))
        )
    )

    professional_score = min(
        10,
        2 * len(professional_hits)
    )

    score = (
        skill_score +
        experience_score +
        interest_score +
        role_score +
        professional_score
    )

    reasons = []

    if skill_hits:
        reasons.append(
            "Technical skills: " + ", ".join(skill_hits[:4])
        )

    if experience_hits:
        reasons.append(
            "Experience signals: " + ", ".join(experience_hits[:3])
        )

    if interest_hits:
        reasons.append(
            "Sector and interest fit: " + ", ".join(interest_hits[:3])
        )

    if role_hits:
        reasons.append(
            "Target-role alignment: " + ", ".join(role_hits[:2])
        )

    if professional_hits:
        reasons.append(
            "Professional context: " + ", ".join(professional_hits[:3])
        )

    if not reasons:
        reasons.append(
            "Limited profile overlap; review the company context before prioritising outreach."
        )

    return {
        **startup,
        "eligible": not eligibility_reasons,
        "eligibility_reasons": eligibility_reasons,
        "score": score,
        "score_breakdown": {
            "skills": skill_score,
            "experience": experience_score,
            "interests": interest_score,
            "roles": role_score,
            "professional_alignment": professional_score
        },
        "matched_skills": skill_hits,
        "matched_interests": interest_hits,
        "matched_roles": role_hits,
        "matched_experience": experience_hits,
        "reasons": reasons
    }


# --------------------------------------------------
# OUTREACH DATABASE HELPERS
# --------------------------------------------------

def outreach_rows() -> dict[str, dict[str, Any]]:

    with connect() as db:
        rows = db.execute("SELECT * FROM outreach").fetchall()

    return {
        row["startup_id"]: dict(row)
        for row in rows
    }


def founder_outreach_rows() -> dict[str, dict[str, Any]]:

    with connect() as db:
        rows = db.execute(
            "SELECT * FROM founder_outreach"
        ).fetchall()

    return {
        row["founder_id"]: dict(row)
        for row in rows
    }


# --------------------------------------------------
# FOUNDER DATABASE
# --------------------------------------------------

def founder_records(
    profile_data: dict[str, Any] | None = None
) -> list[dict[str, Any]]:

    profile_data = profile_data or get_profile()

    # Never recommend founders without a professional profile.
    if not profile_is_ready(profile_data):
        return []

    records = []

    public_bios = {
        "Albinder Dhindsa": "Public founder profile describes his work rebuilding a struggling grocery startup into a large quick-commerce business.",
        "Bhavish Aggarwal": "Public founder profile traces his work from app-based cab services into electric mobility and vehicle manufacturing.",
        "Deepinder Goyal": "Public founder profile describes the evolution from a menu-discovery side project into a food discovery and delivery platform.",
        "Falguni Nayar": "Public founder profile notes that she moved from a long finance career to building a beauty and lifestyle commerce company.",
        "Harshil Mathur": "Public founder profile describes building payment infrastructure for Indian businesses.",
        "Kunal Shah": "Public founder profile describes building a membership-led fintech product focused on rewards and credit-card users.",
        "Nikhil Kamath": "Public founder profile identifies him as a co-founder of Zerodha.",
        "Nithin Kamath": "Public founder profile describes building Zerodha as a bootstrapped stockbroking business.",
        "Ritesh Agarwal": "Public founder profile describes his early work building a branded hospitality network.",
        "Sachin Bansal": "Public founder profile describes co-building Flipkart.",
        "Sridhar Vembu": "Public founder profile describes building a global software business with a bootstrapped operating model.",
        "Vidit Aatrey": "Public founder profile describes building Meesho around online commerce.",
        "Vijay Shekhar Sharma": "Public founder profile describes the evolution of Paytm.",
        "Ananth Narayanan": "Public founder profile records his earlier leadership at Myntra before founding Mensa Brands.",
        "Peyush Bansal": "Public founder profile describes building Lenskart."
    }

    states = founder_outreach_rows()
    contacts = load_founder_contacts()

    for startup in load_startups():

        ranked = rank_startup(
            startup,
            profile_data
        )

        if not ranked["eligible"]:
            continue

        for founder_name in startup.get("founders", []):

            founder_id = founder_key(
                startup,
                founder_name
            )

            record = {
                "id": founder_id,
                "name": founder_name,
                "contacts": [
                    contact for contact in contacts
                    if contact.get("founder", "").strip().casefold()
                    == founder_name.strip().casefold()
                    and contact.get("company", "").strip().casefold()
                    == startup["company"].strip().casefold()
                ],
                "role": "Founder / Co-founder (listed in public company sources)",
                "company_id": startup["id"],
                "company": startup["company"],
                "sector": startup["sector"],
                "city": startup["city"],
                "stage": startup.get("stage", ""),
                "description": startup.get("description", ""),
                "signals": startup.get("signals", []),
                "website": startup.get("website", ""),
                "source": startup.get("source", ""),
                "source_note": startup.get("source_note", ""),
                "professional_background": public_bios.get(
                    founder_name,
                    "Founder association is listed in the cited company/startup source. A sufficiently detailed career biography was not independently verified for this entry."
                ),
                "experience_context": [
                    startup.get("description", ""),
                    "Founder / co-founder of " + startup["company"]
                ],
                "background_source": (
                    "https://buildinindia.org/en/founders/"
                    if founder_name in public_bios
                    else startup.get("source", "")
                ),
                "background_verified": founder_name in public_bios,
                "linkedin_search": (
                    "https://www.linkedin.com/search/results/people/?keywords="
                    + quote_plus(founder_name)
                ),
                "score": ranked["score"],
                "matched_skills": ranked["matched_skills"],
                "matched_interests": ranked["matched_interests"],
                "matched_roles": ranked["matched_roles"],
                "reasons": ranked["reasons"],
                "outreach": states.get(founder_id, {})
            }

            records.append(record)

    return records


# --------------------------------------------------
# CV TEXT CLEANING
# --------------------------------------------------

def clean_extracted_text(value: str) -> str:

    value = value.replace("\u00a0", " ")
    value = value.replace("\u200b", "")

    protected_terms = {
        "ReNew": "__PROTECTED_RENEW__",
        "OpenCV": "__PROTECTED_OPENCV__",
        "TensorFlow": "__PROTECTED_TENSORFLOW__",
        "JavaScript": "__PROTECTED_JAVASCRIPT__",
        "TypeScript": "__PROTECTED_TYPESCRIPT__",
        "Node.js": "__PROTECTED_NODEJS__",
        "PostgreSQL": "__PROTECTED_POSTGRESQL__",
        "MongoDB": "__PROTECTED_MONGODB__",
        "GitHub": "__PROTECTED_GITHUB__"
    }

    for term, placeholder in protected_terms.items():
        value = value.replace(term, placeholder)

    value = re.sub(
        r"([a-z])([A-Z])",
        r"\1 \2",
        value
    )

    for term, placeholder in protected_terms.items():
        value = value.replace(placeholder, term)

    value = re.sub(
        r"([A-Za-z])(\d)",
        r"\1 \2",
        value
    )

    value = re.sub(
        r"(\d)([A-Za-z])",
        r"\1 \2",
        value
    )

    value = re.sub(
        r"[ \t]+",
        " ",
        value
    )

    value = re.sub(
        r" *\n *",
        "\n",
        value
    )

    value = re.sub(
        r"\n{3,}",
        "\n\n",
        value
    )

    value = re.sub(
        r"\s+([,.;:!?])",
        r"\1",
        value
    )

    value = re.sub(
        r"([,;:])(?=\S)",
        r"\1 ",
        value
    )

    return value.strip()


def clean_profile_phrase(
    value: str,
    limit: int = 260
) -> str:

    value = clean_extracted_text(
        str(value or "")
    )

    value = re.sub(
        r"^(experience summary|education summary|experience|education)\s*[:—-]\s*",
        "",
        value,
        flags=re.I
    )

    value = re.sub(
        r"\s*\|\s*",
        ", ",
        value
    )

    value = re.sub(
        r"\s+",
        " ",
        value
    ).strip(" ;,.-")

    if len(value) > limit:
        value = value[:limit].rsplit(" ", 1)[0]

    return value


# --------------------------------------------------
# PERSONAL EMAIL HIGHLIGHTS
# --------------------------------------------------

def profile_email_highlights(
    profile_data: dict[str, Any]
) -> list[str]:

    highlights = []

    education = clean_profile_phrase(
        profile_data.get("education", ""),
        180
    )

    experience = clean_profile_phrase(
        profile_data.get("experience", ""),
        260
    )

    projects = [
        clean_profile_phrase(item, 150)
        for item in profile_data.get("projects", [])
    ]

    companies = [
        clean_profile_phrase(item, 70)
        for item in profile_data.get("past_companies", [])
    ]

    if education:
        highlights.append(
            f"My academic background is in {education}"
        )

    if experience and not re.search(
        r"[a-z]{22,}",
        experience
    ):
        highlights.append(
            f"My experience includes {experience}"
        )

    if projects:
        highlights.append(
            f"One relevant project is {projects[0]}"
        )

    if companies:
        highlights.append(
            f"I have also gained experience with {', '.join(companies[:2])}"
        )

    return highlights[:3]


# --------------------------------------------------
# PERSONALISED EMAIL GENERATION
# --------------------------------------------------

def build_personalised_email(
    founder: dict[str, Any],
    profile_data: dict[str, Any]
) -> tuple[str, str]:

    candidate_name = clean_profile_phrase(
        profile_data.get("name", ""),
        100
    )

    founder_name = clean_profile_phrase(
        founder.get("name", "there"),
        100
    )

    first_name = founder_name.split()[0]

    company = clean_profile_phrase(
        founder.get("company", "your company"),
        120
    )

    sector = clean_profile_phrase(
        founder.get("sector", "technology"),
        80
    ).lower()

    description = clean_profile_phrase(
        founder.get("description", ""),
        240
    )

    overlaps = list(dict.fromkeys(
        founder.get("matched_skills", [])[:3] +
        founder.get("matched_interests", [])[:2]
    ))

    subject = (
        f"Introduction | {candidate_name} — {company}"
    )

    paragraphs = [
        f"Hi {first_name},",

        (
            f"My name is {candidate_name}, and I am "
            "interested in building reliable, useful software."
        )
    ]

    opening = (
        f"I am reaching out after learning about {company} "
        f"and its work in {sector}."
    )

    if description:
        opening += (
            f" I was particularly interested in the company's "
            f"focus on {description.rstrip('.')}."
        )

    paragraphs.append(opening)

    highlights = profile_email_highlights(
        profile_data
    )

    if highlights:

        paragraphs.append(
            ". ".join(
                item.rstrip(".")
                for item in highlights
            ) + "."
        )

    if overlaps:

        paragraphs.append(
            f"My experience with {', '.join(overlaps[:3])} "
            "is one reason I was interested in learning "
            "more about your engineering work."
        )

    else:

        paragraphs.append(
            f"My engineering background has led me to explore "
            f"how teams build and scale products in {sector}."
        )

    paragraphs.append(
        f"I would value the opportunity to learn how your team "
        f"approaches its engineering challenges at {company} "
        "and whether my background could be relevant to the work "
        "you are doing."
    )

    paragraphs.append(
        "If your schedule permits, would you be open to a brief "
        "15-minute conversation? I would be happy to work around "
        "a time convenient for you."
    )

    paragraphs.append(
        f"Kind regards,\n{candidate_name}"
    )

    return subject, "\n\n".join(paragraphs)


# --------------------------------------------------
# CV INFORMATION EXTRACTION
# --------------------------------------------------

def extract_profile_signals(
    text: str
) -> dict[str, Any]:

    catalog = {

        "skills": [
            "Python", "Java", "C++", "C",
            "JavaScript", "TypeScript", "SQL",
            "HTML", "CSS", "React", "Node.js",
            "Express", "Django", ".NET", "C#",
            "PostgreSQL", "MongoDB", "Firebase",
            "Docker", "Kubernetes", "AWS", "Azure",
            "Git", "REST APIs", "Machine Learning",
            "Deep Learning", "TensorFlow", "PyTorch",
            "Scikit-learn", "OpenCV", "NLP", "RAG",
            "LLM", "FastAPI", "Flask", "Pandas",
            "NumPy", "Flutter", "Unity", "Redis",
            "Kafka", "Linux", "System Design"
        ],

        "interests": [
            "AI", "Machine Learning", "Developer Tools",
            "SaaS", "Fintech", "HealthTech",
            "ClimateTech", "EdTech", "E-commerce",
            "Logistics", "Mobility", "Cybersecurity",
            "Data Engineering", "Backend Engineering",
            "Cloud Infrastructure", "Computer Vision",
            "Generative AI"
        ],

        "target_roles": [
            "Software Engineer",
            "Backend Engineer",
            "Frontend Engineer",
            "Full Stack Engineer",
            "AI Engineer",
            "ML Engineer",
            "Data Engineer",
            "DevOps Engineer",
            "Platform Engineer"
        ]
    }

    lowered = text.lower()

    found: dict[str, Any] = {}

    for field, terms in catalog.items():

        matches = [
            term
            for term in terms
            if re.search(
                r"(?<![a-z0-9])" +
                re.escape(term.lower()) +
                r"(?![a-z0-9])",
                lowered
            )
        ]

        if field == "target_roles":

            aliases = {
                "backend engineering": "Backend Engineer",
                "frontend engineering": "Frontend Engineer",
                "full-stack": "Full Stack Engineer",
                "software development": "Software Engineer",
                "machine learning engineering": "ML Engineer",
                "data engineering": "Data Engineer"
            }

            for phrase, role in aliases.items():

                if phrase in lowered and role not in matches:
                    matches.append(role)

        found[field] = matches[:18]

    def section_items(
        patterns: list[str],
        limit: int = 8
    ) -> list[str]:

        lines = [
            re.sub(
                r"^[\s•*–-]+",
                "",
                line
            ).strip()
            for line in text.splitlines()
        ]

        headings = re.compile(
            r"^(education|experience|work experience|employment|"
            r"professional experience|projects?|selected projects|"
            r"achievements?|awards|certifications|skills|"
            r"technical skills|interests|summary|profile)\s*:?$",
            re.I
        )

        selected = []
        active = False

        for line in lines:

            if not line:
                continue

            if headings.match(line):

                active = any(
                    re.search(pattern, line, re.I)
                    for pattern in patterns
                )

                continue

            if active and len(line) > 3:

                selected.append(line[:240])

                if len(selected) >= limit:
                    break

        return selected

    found["education_entries"] = section_items(
        [r"education"],
        6
    )

    found["experience_entries"] = section_items(
        [r"experience|employment"],
        8
    )

    found["project_entries"] = section_items(
        [r"project"],
        8
    )

    found["achievement_entries"] = section_items(
        [r"achievement|award|certification"],
        6
    )

    employer_candidates = []

    for line in found["experience_entries"]:

        match = re.search(
            r"(?:at|@)\s+([A-Z][A-Za-z0-9&., -]{1,60})",
            line
        )

        if match:

            employer = re.split(
                r"\s*[,|–-]\s*(?=(?:19|20)\d{2}|present|current)",
                match.group(1),
                maxsplit=1,
                flags=re.I
            )[0]

            employer_candidates.append(
                employer.strip(" .,;-")
            )

    found["past_companies"] = list(
        dict.fromkeys(employer_candidates)
    )[:8]

    found["projects"] = found["project_entries"]
    found["achievements"] = found["achievement_entries"]

    found["education_summary"] = " | ".join(
        found["education_entries"][:3]
    )

    found["experience_summary"] = " | ".join(
        found["experience_entries"][:4]
    )

    return found
@app.get("/")
def home() -> FileResponse:

    return FileResponse(
        ROOT / "static" / "index.html"
    )


@app.get("/api/health")
def health() -> dict[str, str]:

    return {
        "status": "ok",
        "service": "FoundryReach"
    }


# --------------------------------------------------
# PROFILE MANAGEMENT
# --------------------------------------------------

@app.get("/api/profile")
def profile() -> dict[str, Any]:

    return get_profile()


@app.put("/api/profile")
def save_profile(
    payload: ProfileInput
) -> dict[str, Any]:

    with connect() as db:

        db.execute(
            "UPDATE profile SET payload=? WHERE id=1",
            (payload.model_dump_json(),)
        )

    return payload.model_dump()


# --------------------------------------------------
# CV UPLOAD
# --------------------------------------------------


@app.post("/api/profile/resume")
async def parse_resume(
    file: UploadFile = File(...)
) -> dict[str, Any]:

    filename = (file.filename or "").lower()
    content = await file.read()

    if len(content) > 5_000_000:
        raise HTTPException(
            413,
            "Please upload a file smaller than 5 MB."
        )

    # --------------------------------------------------
    # PDF TEXT EXTRACTION
    # --------------------------------------------------

    if filename.endswith(".pdf"):

        try:
            import io
            import pdfplumber

            page_text = []

            with pdfplumber.open(io.BytesIO(content)) as pdf:

                for page in pdf.pages:

                    words = page.extract_words(
                        x_tolerance=3,
                        y_tolerance=3,
                        keep_blank_chars=False
                    )

                    lines = []

                    for word in sorted(
                        words,
                        key=lambda item: (
                            item["top"],
                            item["x0"]
                        )
                    ):

                        if (
                            not lines
                            or abs(
                                word["top"] - lines[-1]["top"]
                            ) > 3
                        ):
                            lines.append({
                                "top": word["top"],
                                "words": [word]
                            })

                        else:
                            lines[-1]["words"].append(word)

                    extracted_lines = []

                    for line in lines:

                        line["words"].sort(
                            key=lambda item: item["x0"]
                        )

                        extracted_lines.append(
                            " ".join(
                                word["text"]
                                for word in line["words"]
                            )
                        )

                    page_text.append(
                        "\n".join(extracted_lines)
                    )

            text = "\n".join(page_text)

        except Exception as exc:

            raise HTTPException(
                400,
                "I could not read this PDF. Try a text-based PDF or paste your profile manually."
            ) from exc

    # --------------------------------------------------
    # TXT AND MARKDOWN EXTRACTION
    # --------------------------------------------------

    elif filename.endswith((".txt", ".md")):

        text = content.decode(
            "utf-8",
            errors="replace"
        )

    else:

        raise HTTPException(
            415,
            "Supported formats: PDF, TXT and MD."
        )

    # --------------------------------------------------
    # PROFILE INFORMATION EXTRACTION
    # --------------------------------------------------

    if not text.strip():

        raise HTTPException(
            400,
            "No selectable text was found. Paste your profile manually instead."
        )

    text = clean_extracted_text(text)

    signals = extract_profile_signals(text)

    preview_profile = ProfileInput().model_dump()

    preview_profile.update({
        "name": "",
        "email": ""
    })

    for field in (
        "skills",
        "interests",
        "target_roles",
        "past_companies",
        "projects",
        "achievements"
    ):

        if signals.get(field):
            preview_profile[field] = signals[field]

    if signals.get("education_summary"):

        preview_profile["education"] = (
            signals["education_summary"][:180]
        )

    if signals.get("experience_summary"):

        preview_profile["experience"] = (
            signals["experience_summary"][:1200]
        )

    # Recommendations are calculated from the CV preview.
    # The profile is not saved until the user explicitly saves it.

    preview = founder_records(preview_profile)

    preview.sort(
        key=lambda item: (
            item["score"],
            item["name"].lower()
        ),
        reverse=True
    )

    recommended = [
        {
            "name": item["name"],
            "company": item["company"],
            "sector": item["sector"],
            "score": item["score"],
            "reason": item["reasons"][0],
            "id": item["id"]
        }
        for item in preview[:8]
    ]

    return {
        "extracted_text": text[:12000],
        "characters": len(text),
        "suggestions": signals,
        "recommended_founders": recommended,
        "message": (
            "Your CV has been processed. Review the extracted information, "
            "complete any missing details and save your profile to continue."
        )
    }


# --------------------------------------------------
# STARTUP DISCOVERY
# --------------------------------------------------

@app.get("/api/matches")
def matches(
    q: str = "",
    sector: str = "All"
) -> dict[str, Any]:

    profile_data = get_profile()

    if not profile_is_ready(profile_data):

        return {
            "items": [],
            "total": 0,
            "sectors": sorted({
                item["sector"]
                for item in load_startups()
            }),
            "message": (
                "Upload your CV or complete your professional profile "
                "to discover relevant founders."
            )
        }

    states = outreach_rows()

    ranked = [
        rank_startup(item, profile_data)
        for item in load_startups()
    ]

    ranked = [
        item for item in ranked
        if item["eligible"]
    ]

    if sector != "All":

        ranked = [
            item for item in ranked
            if item["sector"] == sector
        ]

    if q.strip():

        query = q.lower().strip()

        ranked = [
            item for item in ranked
            if query in (
                item["company"] + " " +
                item["sector"] + " " +
                item["city"] + " " +
                " ".join(item["founders"])
            ).lower()
        ]

    ranked.sort(
        key=lambda item: (
            item["score"],
            item["company"]
        ),
        reverse=True
    )

    for item in ranked:
        item["outreach"] = states.get(item["id"], {})

    return {
        "items": ranked,
        "total": len(ranked),
        "sectors": sorted({
            item["sector"]
            for item in load_startups()
        })
    }


@app.get("/api/startups/{startup_id}")
def startup_detail(
    startup_id: str
) -> dict[str, Any]:

    profile_data = require_profile()

    startup = next(
        (
            item for item in load_startups()
            if item["id"] == startup_id
        ),
        None
    )

    if not startup:
        raise HTTPException(404, "Startup not found.")

    ranked = rank_startup(
        startup,
        profile_data
    )

    ranked["outreach"] = outreach_rows().get(
        startup_id,
        {}
    )

    return ranked


# --------------------------------------------------
# STARTUP EMAIL GENERATION
# --------------------------------------------------

@app.post("/api/startups/{startup_id}/draft")
def generate_draft(
    startup_id: str
) -> dict[str, str]:

    profile_data = require_profile()

    startup = next(
        (
            item for item in load_startups()
            if item["id"] == startup_id
        ),
        None
    )

    if not startup:
        raise HTTPException(404, "Startup not found.")

    match = rank_startup(
        startup,
        profile_data
    )

    founder_name = (
        startup["founders"][0]
        if startup.get("founders")
        else "there"
    )

    founder_context = {
        "name": founder_name,
        "company": startup["company"],
        "sector": startup["sector"],
        "description": startup.get("description", ""),
        "matched_skills": match["matched_skills"],
        "matched_interests": match["matched_interests"]
    }
    subject, body = build_personalised_email(
        founder_context,
        profile_data
    )

    with connect() as db:

        db.execute(
            """
            UPDATE outreach
            SET draft_subject=?,
                draft_body=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE startup_id=?
            """,
            (subject, body, startup_id)
        )

    return {
        "subject": subject,
        "body": body
    }


@app.put("/api/startups/{startup_id}/draft")
def update_draft(
    startup_id: str,
    payload: DraftInput
) -> dict[str, str]:

    if startup_id not in {
        item["id"] for item in load_startups()
    }:

        raise HTTPException(404, "Startup not found.")

    with connect() as db:

        db.execute(
            """
            UPDATE outreach
            SET draft_subject=?,
                draft_body=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE startup_id=?
            """,
            (
                payload.subject,
                payload.body,
                startup_id
            )
        )

    return {
        "subject": payload.subject,
        "body": payload.body
    }


@app.put("/api/startups/{startup_id}/outreach")
def update_outreach(
    startup_id: str,
    payload: OutreachInput
) -> dict[str, str]:

    allowed = {
        "Not contacted",
        "Draft ready",
        "Approved",
        "Opened in Gmail",
        "Sent",
        "Test sent",
        "Replied",
        "Follow-up",
        "Closed"
    }

    if payload.status not in allowed:

        raise HTTPException(
            400,
            f"Status must be one of: {', '.join(sorted(allowed))}"
        )

    if startup_id not in {
        item["id"] for item in load_startups()
    }:

        raise HTTPException(404, "Startup not found.")

    with connect() as db:

        db.execute(
            """
            UPDATE outreach
            SET status=?,
                note=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE startup_id=?
            """,
            (
                payload.status,
                payload.note,
                startup_id
            )
        )

    return {
        "status": payload.status,
        "note": payload.note
    }
# --------------------------------------------------
# TEST EMAIL SENDING
# --------------------------------------------------

@app.post("/api/test-send")
def test_send(
    payload: TestSendInput
) -> dict[str, str]:

    allowed_recipient = os.getenv(
        "TEST_RECIPIENT",
        ""
    ).strip().lower()

    if (
        not allowed_recipient
        or payload.recipient.strip().lower() != allowed_recipient
    ):

        raise HTTPException(
            403,
            "Sending is locked. Set TEST_RECIPIENT and use that exact address for a self-test."
        )

    host = os.getenv(
        "SMTP_HOST",
        ""
    ).strip()

    if not host:

        raise HTTPException(
            503,
            "SMTP is not configured. Drafting and tracking work without email credentials."
        )

    message = EmailMessage()

    message["Subject"] = payload.subject
    message["From"] = os.getenv(
        "SMTP_FROM",
        allowed_recipient
    )
    message["To"] = allowed_recipient

    message.set_content(payload.body)

    port = int(
        os.getenv("SMTP_PORT", "587")
    )

    with smtplib.SMTP(
        host,
        port,
        timeout=15
    ) as server:

        server.starttls()

        username = os.getenv(
            "SMTP_USERNAME",
            ""
        )

        password = os.getenv(
            "SMTP_PASSWORD",
            ""
        )

        if username:
            server.login(username, password)

        server.send_message(message)

    return {
        "status": "Test email sent to the configured self-test recipient."
    }


# --------------------------------------------------
# FOUNDER DISCOVERY
# --------------------------------------------------

@app.get("/api/founders")
def list_founders(
    q: str = "",
    sector: str = "All"
) -> dict[str, Any]:

    profile_data = get_profile()

    if not profile_is_ready(profile_data):

        return {
            "items": [],
            "total": 0,
            "founder_count": 0,
            "sectors": [],
            "message": (
                "Complete your professional profile before exploring founders."
            )
        }

    items = founder_records(profile_data)

    if sector != "All":

        items = [
            item for item in items
            if item["sector"] == sector
        ]

    if q.strip():

        query = q.lower().strip()

        items = [
            item for item in items
            if query in " ".join([
                item["name"],
                item["company"],
                item["sector"],
                item["city"]
            ]).lower()
        ]

    items.sort(
        key=lambda item: (
            item["score"],
            item["name"].lower()
        ),
        reverse=True
    )

    all_founders = founder_records(profile_data)

    return {
        "items": items,
        "total": len(items),
        "founder_count": len(all_founders),
        "sectors": sorted({
            item["sector"]
            for item in all_founders
        })
    }


@app.get("/api/founders/{founder_id}")
def founder_detail(
    founder_id: str
) -> dict[str, Any]:

    require_profile()

    item = next(
        (
            record for record in founder_records()
            if record["id"] == founder_id
        ),
        None
    )

    if not item:
        raise HTTPException(404, "Founder not found.")

    return item


# --------------------------------------------------
# FOUNDER EMAIL GENERATION
# --------------------------------------------------

@app.post("/api/founders/{founder_id}/draft")
def create_founder_draft(
    founder_id: str
) -> dict[str, str]:

    profile_data = require_profile()

    founder = next(
        (
            record for record in founder_records(profile_data)
            if record["id"] == founder_id
        ),
        None
    )

    if not founder:
        raise HTTPException(404, "Founder not found.")

    subject, body = build_personalised_email(
        founder,
        profile_data
    )

    with connect() as db:

        db.execute(
            """
            UPDATE founder_outreach
            SET draft_subject=?,
                draft_body=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE founder_id=?
            """,
            (
                subject,
                body,
                founder_id
            )
        )

    return {
        "subject": subject,
        "body": body
    }


@app.put("/api/founders/{founder_id}/draft")
def save_founder_draft(
    founder_id: str,
    payload: DraftInput
) -> dict[str, str]:

    if not any(
        record["id"] == founder_id
        for record in founder_records()
    ):

        raise HTTPException(404, "Founder not found.")

    with connect() as db:

        db.execute(
            """
            UPDATE founder_outreach
            SET draft_subject=?,
                draft_body=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE founder_id=?
            """,
            (
                payload.subject,
                payload.body,
                founder_id
            )
        )

    return {
        "subject": payload.subject,
        "body": payload.body
    }


@app.put("/api/founders/{founder_id}/outreach")
def update_founder_outreach(
    founder_id: str,
    payload: OutreachInput
) -> dict[str, str]:

    allowed = {
        "Not contacted",
        "Draft ready",
        "Approved",
        "Opened in Gmail",
        "Sent",
        "Test sent",
        "Replied",
        "Follow-up",
        "Closed"
    }

    if payload.status not in allowed:

        raise HTTPException(
            400,
            "Unsupported outreach status."
        )

    if not any(
        record["id"] == founder_id
        for record in founder_records()
    ):

        raise HTTPException(404, "Founder not found.")

    with connect() as db:

        db.execute(
            """
            UPDATE founder_outreach
            SET status=?,
                note=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE founder_id=?
            """,
            (
                payload.status,
                payload.note,
                founder_id
            )
        )

    return {
        "status": payload.status,
        "note": payload.note
    }


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.get("/api/dashboard")
def dashboard() -> dict[str, Any]:

    profile_data = get_profile()

    states = list(
        outreach_rows().values()
    )

    counts: dict[str, int] = {}

    for row in states:

        counts[row["status"]] = (
            counts.get(row["status"], 0) + 1
        )

    founder_states = list(
        founder_outreach_rows().values()
    )

    founder_counts: dict[str, int] = {}

    for row in founder_states:

        founder_counts[row["status"]] = (
            founder_counts.get(row["status"], 0) + 1
        )

    return {
        "startup_count": len(load_startups()),
        "founder_count": (
            len(founder_records(profile_data))
            if profile_is_ready(profile_data)
            else 0
        ),
        "tracked_count": len(founder_states),
        "status_counts": counts,
        "founder_status_counts": founder_counts,
        "profile": profile_data,
        "profile_ready": profile_is_ready(profile_data)
    }
