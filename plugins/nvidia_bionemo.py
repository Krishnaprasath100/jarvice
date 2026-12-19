"""
JARVIS Plugin: NVIDIA BioNeMo Skills Pack (plugins/nvidia_bionemo.py)
Covers Boltz-2 NIM, CodonFM, Complexa protein/binder design, cuEquivariance, and life-sciences AI.
"""
from __future__ import annotations

from plugins._nvidia_skills_index import run_pack_plugin

PLUGIN = {
    "name": "nvidia_bionemo",
    "description": (
        "NVIDIA BioNeMo plugin pack: protein structure prediction (Boltz-2 NIM), CodonFM, "
        "Complexa binder design, PDB evaluation, and cuEquivariance skills. Use for "
        "BioNeMo, molecular biology, or drug discovery tasks."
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
                "description": "BioNeMo skill name or keyword (e.g. 'boltz2', 'codonfm', 'complexa', 'cuequivariance').",
            },
            "task": {
                "type": "STRING",
                "description": "Specific BioNeMo task to complete (for 'apply_skill').",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return run_pack_plugin(parameters, pack="nvidia-bionemo", label="NVIDIA BioNeMo", player=player)
