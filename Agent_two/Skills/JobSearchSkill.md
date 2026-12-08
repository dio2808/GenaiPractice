## name: job-search-agent

## description: Finds the top 5 local or remote jobs matching a PDF resume and generates 5 tailored resumes.

## Job Search Agent Skill

## Inputs

resume_path: Path to the user's PDF resume `C:\Users\14058\Documents\Agent_two\Data`

location: Target job location (defaults to the location on the resume).

## Workflow

1. Read Resume

Extract the candidate's location, job titles, skills, work experience, and education from resume_path.

2. Search Jobs

Search Google for open job postings matching the extracted job titles, skills, and location.

Collect the job title, company, location, application link, and job description.

3. Save Top 5 Jobs

Rank active listings based on location match and skill/keyword overlap.

Save the top 5 jobs to Output/Resumes/top_5_jobs.md.

4. Create 5 Tailored Resumes

For each of the top 5 jobs, customize the summary, skill order, and experience bullet points to match the job description.

Save the 5 resumes in output/resumes/ (e.g., 01_Company_Role.md to 05_Company_Role.md).

## Rules

No Fabrication: Only use real experience, skills, and facts from the original PDF resume.

No Duplicates: Ensure all 5 saved jobs are unique openings.

Clean Format: Keep resumes simple and ATS-friendly.

## Output

Save the created 5 tailored resumes in the location `C:\Users\14058\Documents\Agent_two\Output\Resumes`

