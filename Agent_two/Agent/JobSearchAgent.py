import html
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent.parent
RESUME_PATH = BASE_DIR / "Data" / "resume.pdf"
SKILL_PATH = BASE_DIR / "Skills" / "JobSearchSkill.md"
OUTPUT_DIR = BASE_DIR / "Output" / "Resumes"
TOP_JOBS_PATH = OUTPUT_DIR / "top_2_jobs.md"

AGENT_MODEL_ID = "gemini-3.5-flash"
FAST_MODEL_ID = "gemini-3.5-flash-lite"
TOP_N = 2

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def load_env_variables():
    """Load environment variables from the .env file and validate the API key."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        raise FileNotFoundError(f".env file not found at {env_path}")
    load_dotenv(dotenv_path=env_path)
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError("GEMINI_API_KEY is missing from the .env file")
    return api_key


def load_skill_instructions():
    """Load the skill definition so its rules guide every LLM call."""
    return SKILL_PATH.read_text(encoding="utf-8") if SKILL_PATH.exists() else ""


def extract_text_from_pdf(pdf_path):
    """Extract text from a PDF and normalise the broken whitespace pypdf produces."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Resume PDF not found at {pdf_path}")
    reader = PdfReader(str(pdf_path))
    raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    text = re.sub(r"[ \t]*\n[ \t]*\n(?=\S)", " ", raw)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s*●\s*", "\n- ", text)
    return text.strip()


def _split_csv_items(raw_line):
    """Split a comma- or semicolon-separated line into clean non-empty strings."""
    cleaned = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", raw_line.strip())
    return [item.strip(" -*•") for item in re.split(r"[,;|\n]+", cleaned) if item.strip(" -*•")]


def extract_profile_from_resume(client, resume_text):
    """Extract candidate details as plain text lines without using JSON."""
    system = (
        "You are an expert resume parser. Extract the candidate's name, "
        "target full-time job titles (prioritizing Generative AI, Data Analytics, and Software/CS roles; "
        "exclude part-time student roles like Proctor or Research Assistant unless no other titles exist), "
        "and technical skills from the resume below.\n"
        "Respond ONLY in this exact plain-text format (no markdown code blocks):\n"
        "NAME: <candidate name>\n"
        "TITLES: <comma-separated list of job titles>\n"
        "SKILLS: <comma-separated list of technical skills>"
    )
    prompt = f"Parse this resume:\n\n{resume_text}"

    response = client.models.generate_content(
        model=FAST_MODEL_ID,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.1,
        ),
    )

    profile = {"name": "Candidate", "job_titles": [], "skills": []}
    for line in (response.text or "").splitlines():
        upper = line.upper().strip()
        if upper.startswith("NAME:"):
            val = line.split(":", 1)[1].strip()
            if val:
                profile["name"] = val
        elif upper.startswith("TITLES:"):
            profile["job_titles"] = _split_csv_items(line.split(":", 1)[1])
        elif upper.startswith("SKILLS:"):
            profile["skills"] = _split_csv_items(line.split(":", 1)[1])
    return profile


def _fetch_google_snippets(query, max_results=8):
    """Fetch organic search snippets directly from Google Search."""
    url = f"https://www.google.com/search?q={quote_plus(query)}&num={max_results}&hl=en"
    snippets = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        if resp.status_code != 200:
            return snippets
        soup = BeautifulSoup(resp.text, "html.parser")
        for g in soup.select("div.g, div.tF2Cxc"):
            title_el = g.select_one("h3")
            link_el = g.select_one("a[href]")
            desc_el = g.select_one("div.VwiC3b, span.aCOpRe, div[data-sncf]")
            if not title_el or not link_el:
                continue
            href = link_el["href"]
            if href.startswith("/url?"):
                href = parse_qs(urlparse(href).query).get("q", [""])[0]
            if not href.startswith("http") or "google.com" in href:
                continue
            snippets.append({
                "title": title_el.get_text(" ", strip=True),
                "url": href,
                "description": desc_el.get_text(" ", strip=True) if desc_el else "",
            })
    except requests.RequestException:
        pass
    return snippets


def _fetch_fallback_job_feeds(titles):
    """Fallback to public XML/RSS job boards if Google blocks automated requests."""
    keywords = [t.lower() for t in titles] + ["ai", "python", "data", "engineer", "analyst"]
    feeds = [
        "https://weworkremotely.com/categories/remote-programming-jobs.rss",
        "https://remotive.com/remote-jobs/feed",
    ]
    results = []
    for feed_url in feeds:
        try:
            resp = requests.get(feed_url, headers=HEADERS, timeout=12)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item"):
                raw_title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc_html = item.findtext("description") or ""
                clean_desc = BeautifulSoup(html.unescape(desc_html), "html.parser").get_text(" ", strip=True)
                haystack = f"{raw_title} {clean_desc[:400]}".lower()
                if any(k in haystack for k in keywords):
                    results.append({
                        "title": raw_title,
                        "url": link,
                        "description": clean_desc[:1200],
                    })
                if len(results) >= 10:
                    return results
        except (requests.RequestException, ET.ParseError):
            continue
    return results


def _parse_job_blocks(raw_text):
    """Parse plain-text job blocks separated by '---' into job dictionaries."""
    jobs = []
    blocks = re.split(r"\n-{3,}\n", raw_text.strip())
    for block in blocks:
        job = {"title": "", "company": "", "url": "", "description": ""}
        desc_lines = []
        for line in block.splitlines():
            stripped = line.strip()
            low = stripped.lower()
            if low.startswith("title:"):
                job["title"] = stripped.split(":", 1)[1].strip()
            elif low.startswith("company:"):
                job["company"] = stripped.split(":", 1)[1].strip()
            elif low.startswith("url:"):
                job["url"] = stripped.split(":", 1)[1].strip()
            elif low.startswith("description:"):
                desc_lines.append(stripped.split(":", 1)[1].strip())
            elif stripped:
                desc_lines.append(stripped)
        job["description"] = " ".join(desc_lines).strip()
        if job["title"] and job["company"]:
            jobs.append(job)
    return jobs


def search_jobs(client, profile):
    """Search Google for open jobs and parse plain-text blocks without JSON."""
    titles = profile["job_titles"][:3] or ["Generative AI Engineer", "Data Analyst"]
    query = (
        f'("{titles[0]}" OR "{titles[-1]}") '
        f'(site:boards.greenhouse.io OR site:jobs.lever.co OR site:jobs.ashbyhq.com OR "apply")'
    )
    print(f"    Searching Google for: {titles[0]}")

    raw_results = _fetch_google_snippets(query, max_results=10)
    if not raw_results:
        print("    Google search returned 0 direct HTML results; checking public job feeds...")
        raw_results = _fetch_fallback_job_feeds(titles)

    if not raw_results:
        return []

    formatted = "\n---\n".join(
        f"RESULT TITLE: {r['title']}\nURL: {r['url']}\nSNIPPET: {r['description']}"
        for r in raw_results[:10]
    )
    prompt = (
        "Extract real job openings from the search results below. "
        "Infer the clean job TITLE and COMPANY name from each result.\n"
        "Output ONLY blocks separated by a line containing --- in this exact format:\n"
        "TITLE: <job title>\n"
        "COMPANY: <company name>\n"
        "URL: <job url>\n"
        "DESCRIPTION: <short role summary>\n"
        "---\n\n"
        f"SEARCH RESULTS:\n{formatted}"
    )

    try:
        response = client.models.generate_content(
            model=FAST_MODEL_ID,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.1),
        )
        parsed_jobs = _parse_job_blocks(response.text or "")
        if parsed_jobs:
            return parsed_jobs
    except errors.APIError as e:
        print(f"    Warning structuring jobs with Gemini: {e}")

    return [
        {
            "title": r["title"][:80],
            "company": urlparse(r["url"]).netloc.replace("www.", "") or "Hiring Company",
            "url": r["url"],
            "description": r["description"] or r["title"],
        }
        for r in raw_results[:TOP_N]
    ]


def _tokens(text):
    """Extract lowercase word tokens from a string."""
    if not text:
        return set()
    return set(re.findall(r"[a-z0-9+#.-]+", text.lower()))


def score_job(job, profile):
    """Score a job by skill overlap (0-75) and title keyword overlap (0-25)."""
    job_text = f"{job.get('title', '')} {job.get('description', '')}".lower()
    skills = [s.lower() for s in profile["skills"]]
    skill_hits = sum(1 for s in skills if s and s in job_text)
    title_tokens = (
        set().union(*(_tokens(t) for t in profile["job_titles"]))
        if profile["job_titles"]
        else set()
    )
    title_overlap = len(title_tokens & _tokens(job.get("title"))) / max(len(title_tokens), 1)
    keyword_score = min(skill_hits / max(min(len(skills), 10), 1), 1.0) * 75 + title_overlap * 25
    return round(keyword_score, 1)


def rank_top_jobs(jobs, profile, n=TOP_N):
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
        job["score"] = score_job(job, profile)
        unique.append(job)
    return sorted(unique, key=lambda j: j["score"], reverse=True)[:n]


def save_top_jobs(jobs, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Top Recommended Jobs\n"]
    for i, job in enumerate(jobs, 1):
        lines += [
            f"## {i}. {job['title']} - {job['company']}",
            f"- **Match score:** {job['score']}/100",
            f"- **Apply:** {job.get('url', 'N/A')}",
            "",
            job.get("description", ""),
            "",
        ]
    output_path.write_text("\n".join(lines), encoding="utf-8")


def find_fabricated_terms(tailored, resume_text, job):
    """Terms copied from the job description into the resume that the original lacks."""
    original = resume_text.lower()
    candidates = set(re.findall(r"\b[A-Z][A-Za-z0-9+#.\-]{1,}\b", job.get("description", "")))
    return sorted(
        t
        for t in candidates
        if t.lower() not in original
        and re.search(rf"\b{re.escape(t)}\b", tailored)
        and t.lower()
        not in {
            "the", "a", "an", "and", "must", "requires", "works", "design",
            "build", "lead", "focus", "responsibilities", "includes",
        }
    )


def remove_fabrications(client, tailored, resume_text, job, system):
    """Enforce the No Fabrication rule using the fast lightweight model."""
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
    response = client.models.generate_content(
        model=FAST_MODEL_ID,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.1,
        ),
    )
    return strip_code_fences(response.text)


def tailor_resume(client, resume_text, job, skill_rules):
    """Rewrite the resume for one job using the free-tier flagship model."""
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
        f"JOB: {job['title']} at {job['company']}\n"
        f"DESCRIPTION: {job.get('description', '')}\n\n"
        f"ORIGINAL RESUME:\n{resume_text}"
    )
    try:
        response = client.models.generate_content(
            model=AGENT_MODEL_ID,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.3,
            ),
        )
    except errors.APIError:
        response = client.models.generate_content(
            model=FAST_MODEL_ID,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.3,
            ),
        )
    tailored = strip_code_fences(response.text)
    return remove_fabrications(client, tailored, resume_text, job, system)


def safe_filename(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:40] or "Unknown"


def strip_code_fences(text):
    """Remove any ```markdown or ```tex fences from the LLM output."""
    return re.sub(r"^```(?:markdown|md|tex)?\n(.*?)\n```$", r"\1", text.strip(), flags=re.DOTALL).strip()


def save_tailored_resumes(client, resume_text, jobs, skill_rules, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, job in enumerate(jobs, 1):
        print(f"  Tailoring resume {i}/{len(jobs)}: {job['title']} @ {job['company']}")
        content = tailor_resume(client, resume_text, job, skill_rules)
        path = output_dir / f"{i:02d}_{safe_filename(job['company'])}_{safe_filename(job['title'])}.md"
        path.write_text(content, encoding="utf-8")
        paths.append(path)
    return paths


def main():
    api_key = load_env_variables()
    client = genai.Client(api_key=api_key)
    skill_rules = load_skill_instructions()

    print("1/4 Reading resume...")
    resume_text = extract_text_from_pdf(RESUME_PATH)
    profile = extract_profile_from_resume(client, resume_text)
    print(f"    Candidate: {profile.get('name')}")
    print(f"    Target titles: {', '.join(profile['job_titles'][:4])}")

    print("2/4 Searching Google for open jobs...")
    jobs = search_jobs(client, profile)
    print(f"    Found {len(jobs)} postings")
    if not jobs:
        sys.exit("No job postings found. Check your internet connection and try again.")

    print("3/4 Ranking and saving top jobs...")
    top_jobs = rank_top_jobs(jobs, profile)
    save_top_jobs(top_jobs, TOP_JOBS_PATH)
    print(f"    Saved {TOP_JOBS_PATH}")

    print("4/4 Creating tailored resumes...")
    paths = save_tailored_resumes(client, resume_text, top_jobs, skill_rules, OUTPUT_DIR)
    for p in paths:
        print(f"    Saved {p}")
    print("Job search and resume tailoring completed successfully.")


if __name__ == "__main__":
    main()