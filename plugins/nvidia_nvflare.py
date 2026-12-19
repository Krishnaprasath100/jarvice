"""
JARVIS Plugin: NVIDIA FLARE Skills Pack (plugins/nvidia_nvflare.py)
Covers NVIDIA FLARE federated learning setup, jobs, privacy, and multi-site training skills.
"""
from __future__ import annotations

from plugins._nvidia_skills_index import run_pack_plugin

PLUGIN = {
    "name": "nvidia_nvflare",
    "description": (
        "NVIDIA FLARE (NVFlare) plugin pack: federated learning pipelines, job setup, "
        "simulation, and secure multi-site model training skills."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'search', 'read_skill', 'apply_skill'.",
            },
            "query": {
                "type": "STRING",
                "description": "NVFlare skill name or keyword.",
            },
            "task": {
                "type": "STRING",
                "description": "Specific NVFlare task to complete (for 'apply_skill').",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return run_pack_plugin(parameters, pack="nvidia-nvflare", label="NVIDIA NVFlare", player=player)
