import json
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent.parent
RESUME_PATH = BASE_DIR / "Data" / "resume.pdf"
SKILL_PATH = BASE_DIR / "Skills" / "JobSearchSkill.md"
OUTPUT_DIR = BASE_DIR / "Output" / "Resumes"
TOP_JOBS_PATH = OUTPUT_DIR / "top_5_jobs.md"

MODEL_ID = "gemini-3.5-flash"
SEARCH_MODEL_IDS = ["gemini-3.5-flash", "gemini-4-carbon"]
TOP_N = 5

def load_env_variables():
    """Load environment variables from the .env file and validate the API key."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        raise FileNotFoundError(f".env file not found at {env_path}")
    load_dotenv(dotenv_path=env_path)
    if not os.getenv("GEMINI_API_KEY"):
        raise EnvironmentError("GEMINI_API_KEY is missing from the .env file")


def load_skill_instructions():
    """Load the skill definition so its rules guide every LLM call."""
    return SKILL_PATH.read_text(encoding="utf-8") if SKILL_PATH.exists() else ""


def get_client():
    return genai.Client(api_key=os.getenv("GEMINI_API_KEY"))


def chat(client, prompt, system="", model=MODEL_ID, max_tokens=4096, tools=None):
    """Send a request to Gemini and return the response text."""
    config = types.GenerateContentConfig(
        system_instruction=system or None,
        max_output_tokens=max_tokens,
        temperature=0.2,
        tools=tools,
    )
    response = client.models.generate_content(model=model, contents=prompt, config=config)
    content = response.text or ""
    return re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()


def is_rate_limit(error):
    return isinstance(error, errors.APIError) and error.code == 429


def parse_json(text):
    """Extract the first JSON object/array from an LLM response."""
    text = re.sub(r"```(?:json)?", "", text)
    match = re.search(r"(\{.*\}|\[.*\])", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"No JSON found in model response:\n{text[:500]}")
    return json.loads(match.group(1))


def extract_text_from_pdf(pdf_path):
    """Extract text from a PDF and normalise the broken whitespace pypdf produces."""
    reader = PdfReader(str(pdf_path))
    raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    # pypdf often emits one word per line ("word \n \n word"); collapse those.
    text = re.sub(r"[ \t]*\n[ \t]*\n(?=\S)", " ", raw)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s*●\s*", "\n- ", text)
    return text.strip()


def extract_profile_from_resume(client, resume_text):
    """Use the LLM to pull structured profile info from the resume."""
    prompt = (
        "Extract the candidate profile from this resume. Respond with ONLY a JSON object "
        "with keys: name (str), location (str, city/state), job_titles (list of target "
        "job titles based on their experience), skills (list of str), "
        "years_experience (number or null), education (list of str).\n\n"
        f"RESUME:\n{resume_text}"
    )
    profile = parse_json(chat(client, prompt))
    profile.setdefault("skills", [])
    profile.setdefault("job_titles", [])
    profile.setdefault("location", "")
    return profile


def search_jobs(client, profile, location):
    """Search the web for open job postings matching the profile."""
    titles = ", ".join(profile["job_titles"][:4])
    skills = ", ".join(profile["skills"][:15])
    prompt = (
        f"Search the web for currently open job postings for these roles: {titles}. "
        f"Location: {location} (also include remote roles). Key skills: {skills}.\n"
        "Find at least 10 distinct, real, active openings from job boards or company career pages. "
        "Respond with ONLY a JSON array; each item has keys: title, company, location, url, "
        "description (2-4 sentences summarising responsibilities and required skills). "
        "Do not invent postings; only include ones you found in search results."
    )
    text, last_error = None, None
    for model in SEARCH_MODEL_IDS:
        try:
            text = chat(client, prompt, model=model, max_tokens=8192,
                        tools=[types.Tool(google_search=types.GoogleSearch())])
            break
        except errors.APIError as e:
            if not is_rate_limit(e):
                raise
            print(f"    Rate limit on {model}, trying next search model...")
            last_error = e
    if text is None:
        raise SystemExit(f"All search models are rate limited. Try again later.\n{last_error}")
    text = re.sub(r"【[^】]*】", "", text)  # strip citation markers
    jobs = parse_json(text)
    if isinstance(jobs, dict):
        jobs = jobs.get("jobs", [])
    return [j for j in jobs if isinstance(j, dict) and j.get("title") and j.get("company")]

def _tokens(text):
    """Extract lowercase word tokens from a string."""
    if not text:
        return set()
    return set(re.findall(r"[a-z0-9+#.-]+", text.lower()))


def score_job(job, profile, location):
    """Score a job by location match (0-40) and skill/keyword overlap (0-60)."""
    job_text = f"{job.get('title', '')} {job.get('description', '')}".lower()
    skills = [s.lower() for s in profile["skills"]]
    skill_hits = sum(1 for s in skills if s and s in job_text)
    title_tokens = set().union(*(_tokens(t) for t in profile["job_titles"])) if profile["job_titles"] else set()
    title_overlap = len(title_tokens & _tokens(job.get("title"))) / max(len(title_tokens), 1)
    keyword_score = min(skill_hits / max(min(len(skills), 10), 1), 1.0) * 45 + title_overlap * 15

    job_loc = (job.get("location") or "").lower()
    # Match on city, state code or ZIP (e.g. "Columbus, OH 43215" -> columbus / oh / 43215).
    loc_parts = [p for p in re.split(r"[,|\s]+", location.lower()) if len(p) >= 2]
    if any(re.search(rf"\b{re.escape(p)}\b", job_loc) for p in loc_parts):
        location_score = 40
    elif "remote" in job_loc:
        location_score = 30
    else:
        location_score = 0
    return round(location_score + keyword_score, 1)


def rank_top_jobs(jobs, profile, location, n=TOP_N):
    """Deduplicate jobs and return the top n by score."""
    seen, unique = set(), []
    for job in jobs:
        key = (job.get("url") or "").rstrip("/").lower() or (
            f"{job['company']}|{job['title']}".lower()
        )
        alt_key = f"{job['company']}|{job['title']}".lower()
        if key in seen or alt_key in seen:
            continue
        seen.update({key, alt_key})
        job["score"] = score_job(job, profile, location)
        unique.append(job)
    return sorted(unique, key=lambda j: j["score"], reverse=True)[:n]


def save_top_jobs(jobs, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Top 5 Recommended Jobs\n"]
    for i, job in enumerate(jobs, 1):
        lines += [
            f"## {i}. {job['title']} - {job['company']}",
            f"- **Location:** {job.get('location', 'N/A')}",
            f"- **Match score:** {job['score']}/100",
            f"- **Apply:** {job.get('url', 'N/A')}",
            "",
            job.get("description", ""),
            "",
        ]
    output_path.write_text("\n".join(lines), encoding="utf-8")


def tailor_resume(client, resume_text, job, skill_rules):
    """Rewrite the resume for one job, without fabricating anything."""
    system = (
        "You are an expert resume writer. Follow these skill instructions:\n"
        f"{skill_rules}\n\n"
        "STRICT RULE: use only facts, experience, skills, dates and employers present in the "
        "original resume. Never add skills, tools, metrics or roles that are not in it."
    )
    prompt = (
        f"Tailor this resume for the job below. Rewrite the professional summary, reorder "
        f"skills to put the most relevant first, and rephrase experience bullet points to "
        f"emphasise relevance to the job description. Output clean, ATS-friendly Markdown only.\n\n"
        f"JOB: {job['title']} at {job['company']} ({job.get('location', '')})\n"
        f"DESCRIPTION: {job.get('description', '')}\n\n"
        f"ORIGINAL RESUME:\n{resume_text}"
    )
    tailored = chat(client, prompt, system=system, max_tokens=6000)
    return remove_fabrications(client, tailored, resume_text, job, system)


def find_fabricated_terms(tailored, resume_text, job):
    """Terms copied from the job description into the resume that the original lacks."""
    original = resume_text.lower()
    candidates = set(re.findall(r"\b[A-Z][A-Za-z0-9+#.\-]{1,}\b", job.get("description", "")))
    return sorted(
        t for t in candidates
        if t.lower() not in original and re.search(rf"\b{re.escape(t)}\b", tailored)
        and t.lower() not in {"the", "a", "an", "and", "must", "requires", "works", "design",
                               "build", "lead", "focus", "responsibilities", "includes"}
    )


def remove_fabrications(client, tailored, resume_text, job, system):
    """Enforce the No Fabrication rule: strip job-description terms not in the resume."""
    bad_terms = find_fabricated_terms(tailored, resume_text, job)
    if not bad_terms:
        return tailored
    print(f"    Removing unsupported terms: {', '.join(bad_terms)}")
    prompt = (
        "The resume below mentions terms that are NOT in the candidate's original resume: "
        f"{', '.join(bad_terms)}. Remove every claim of these skills/tools/experiences (you may "
        "keep a term only if it is the target job title or company name). Change nothing else. "
        f"Output the corrected Markdown resume only.\n\nRESUME:\n{tailored}"
    )
    return chat(client, prompt, system=system, max_tokens=6000)


def safe_filename(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:40] or "Unknown"


def save_tailored_resumes(client, resume_text, jobs, skill_rules, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, job in enumerate(jobs, 1):
        print(f"  Tailoring resume {i}/{len(jobs)}: {job['title']} @ {job['company']}")
        content = tailor_resume(client, resume_text, job, skill_rules)
        content = strip_tex_fences(content)
        path = output_dir / f"{i:02d}_{safe_filename(job['company'])}_{safe_filename(job['title'])}.tex"
        path.write_text(content, encoding="utf-8")
        paths.append(path)
    return paths

def strip_tex_fences(text):
    """Remove any ```tex fences from the LLM output."""
    return re.sub(r"```(?:tex)?\n(.*?)\n```", r"\1", text, flags=re.DOTALL).strip()

def main(location=None):
    load_env_variables()
    client = get_client()
    skill_rules = load_skill_instructions()

    print("1/4 Reading resume...")
    resume_text = extract_text_from_pdf(RESUME_PATH)
    profile = extract_profile_from_resume(client, resume_text)
    location = location or profile.get("location") or "Remote"
    print(f"    Candidate: {profile.get('name')} | Location: {location}")
    print(f"    Target titles: {', '.join(profile['job_titles'][:4])}")

    print("2/4 Searching the web for open jobs...")
    jobs = search_jobs(client, profile, location)
    print(f"    Found {len(jobs)} postings")
    if not jobs:
        sys.exit("No job postings found. Try again or pass a different location.")

    print("3/4 Ranking and saving top jobs...")
    top_jobs = rank_top_jobs(jobs, profile, location)
    save_top_jobs(top_jobs, TOP_JOBS_PATH)
    print(f"    Saved {TOP_JOBS_PATH}")

    print("4/4 Creating tailored resumes...")
    paths = save_tailored_resumes(client, resume_text, top_jobs, skill_rules, OUTPUT_DIR)
    for p in paths:
        print(f"    Saved {p}")
    print("Job search and resume tailoring completed successfully.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
