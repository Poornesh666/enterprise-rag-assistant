# ---------------------------------------------------------
# Query Groq LLM
# ---------------------------------------------------------

from groq import Groq
from fastapi import HTTPException

from app.core.config import settings
from app.core.logging import logger

client = Groq(
    api_key=settings.groq_api_key,
)


def generate_response(prompt: str) -> str:
    try:
        response = client.chat.completions.create(
            model=settings.groq_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
        )
        return response.choices[0].message.content
    except Exception as exc:
        logger.error(f"Groq LLM request failed ({type(exc).__name__}).")
        raise HTTPException(
            status_code=503,
            detail="AI generation service is temporarily unavailable.",
        ) from exc
        
    