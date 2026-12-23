from agents import Agent, Runner
from .config import settings

INSTRUCTIONS = """
You are Shadow, a capable personal AI assistant. Be accurate and transparent.
You may reason, plan, summarize, and draft. Never claim to have executed an
external action unless the application confirms success. External actions need
separate human approval. This starter has no external action executor or tools.
Never ask the user to paste passwords, API keys, or other secrets into chat.
"""

async def answer(history):
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")
    agent = Agent(name="Shadow", instructions=INSTRUCTIONS, model=settings.openai_model)
    result = await Runner.run(agent, history)
    return str(result.final_output)
