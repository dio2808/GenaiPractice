---
name: job-search
description: Analyze a candidate PDF resume, identify matching roles, search live job postings, and format a ranked recommendation report.
---

# Job Search Skill

## Goal
Find active job openings that align with the candidate's skills, experience level, domain background, and location preferences based on the extracted resume text.

## Workflow
1. **Extract Profile Signals:** Identify core technical and domain skills, years of experience, education, past responsibilities, and target role titles from the resume.
2. **Define Search Criteria:** Formulate targeted job search queries using primary role titles, key tools/skills, and the requested location or remote preference.
3. **Evaluate & Rank Matches:** Filter out irrelevant or clearly mismatched roles. Prioritize openings that match both core skills and seniority.
4. **Write Output Report:** Save the curated list to `output/recommendedJobs.md` using the required format below.

## Output Format (`output/recommendedJobs.md`)
For each recommended role (aim for 5–8 strong matches), include:

- **Role & Company:** `<Job Title>` — `<Company Name>`
- **Location / Work Mode:** `<City, State | Hybrid | Remote>`
- **Fit Summary:** 1–2 sentences explaining which resume skills and experiences align with the role.
- **Potential Gaps or Watchouts:** Any missing tool, domain nuance, or requirement to verify.
- **Link:** `<Direct job posting URL>`

## Guardrails
- Only include active, verifiable postings returned by search—do not invent job titles, companies, or URLs.
- Be transparent when a posting lacks salary details, exact remote/hybrid terms, or a direct application link.
- Keep recommendations concise, factual, and grounded in the resume text.
