"""
JARVIS Plugin: NVIDIA DOCA Skills Pack (plugins/nvidia_doca.py)
Covers NVIDIA DOCA SDK, BlueField DPU networking, acceleration, and telemetry skills.
"""
from __future__ import annotations

from plugins._nvidia_skills_index import run_pack_plugin

PLUGIN = {
    "name": "nvidia_doca",
    "description": (
        "NVIDIA DOCA plugin pack: BlueField DPU, DOCA SDK networking, hardware offload, "
        "and telemetry skills. Use for NVIDIA DOCA or DPU engineering questions."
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
                "description": "DOCA skill name or keyword.",
            },
            "task": {
                "type": "STRING",
                "description": "Specific DOCA task to complete (for 'apply_skill').",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return run_pack_plugin(parameters, pack="nvidia-doca", label="NVIDIA DOCA", player=player)
