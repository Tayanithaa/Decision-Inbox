from pathlib import Path

from agents.service import create_agent_app

app = create_agent_app(Path(__file__).with_name("agent_card.json"))
