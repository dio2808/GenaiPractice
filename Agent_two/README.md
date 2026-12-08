# Job Search Agent

A local job search agent that reads a candidate's PDF resume, searches the web for matching open roles, ranks the top 5 openings by location and keyword alignment, and generates 5 tailored resumes aligned with each job description.

## Overview

- **Resume Ingestion:** Parses text and key skills from a local PDF resume.
- **Job Discovery:** Queries search results for open positions matching the extracted profile.
- **Ranking & Selection:** Filters and ranks openings using location proximity and keyword overlap to select the top 5 roles.
- **Tailored Resume Generation:** Produces 5 role-specific resumes adapted to each selected job description while staying grounded in the source resume.

## Workflow

1. Load and extract skills, experience, and target roles from the input PDF resume.
2. Search for open job listings matching the candidate's background.
3. Score and rank listings by user location and keyword match, then save the top 5 openings.
4. Generate a tailored resume for each of the top 5 job descriptions.