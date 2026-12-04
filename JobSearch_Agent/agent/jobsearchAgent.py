import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from tools.pdf_parser import extract_text_from_pdf

BASE_DIR = Path(__file__).resolve().parent.parent
RESUME_PATH = BASE_DIR / "data" / "resume.pdf"
SKILL_PATH = BASE_DIR / "skills" / "job-search" / "SKILL.md"
OUTPUT_PATH = BASE_DIR / "output" / "recommendedJobs.md"
MODEL_ID = "qwen/qwen3.8-27b"


def load_environment_variables() -> str:
    """Load environment variables from the .env file and return GROQ_API_KEY."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        raise FileNotFoundError(f".env file not found at {env_path}")
    load_dotenv(dotenv_path=env_path)
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError(f"GROQ_API_KEY is missing or empty in {env_path}")
    return api_key


def job_search_agent(
    resume_path: Path,
    skill_path: Path,
    output_path: Path,
    model_id: str,
) -> None:
    """Perform job search recommendations based on the resume and skill instructions."""
    groq_api_key = load_environment_variables()

    client = OpenAI(
        api_key=groq_api_key,
        base_url="https://api.groq.com/openai/v1",
    )

    resume_text = extract_text_from_pdf(resume_path)

    with open(skill_path, "r", encoding="utf-8") as skill_file:
        skills = skill_file.read()

    prompt = (
        f"Based on the following resume:\n{resume_text}\n\n"
        f"And the following skills:\n{skills}\n\n"
        "Please recommend suitable job opportunities."
    )

    response = client.chat.completions.create(
        model=model_id,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=4096,
    )

    content = response.choices[0].message.content or ""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as output_file:
        output_file.write(content)


if __name__ == "__main__":
    job_search_agent(RESUME_PATH, SKILL_PATH, OUTPUT_PATH, MODEL_ID)