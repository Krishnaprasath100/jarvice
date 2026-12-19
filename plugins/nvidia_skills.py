"""
JARVIS Plugin: NVIDIA Skills Master Hub (plugins/nvidia_skills.py)
Provides access to all 536 official NVIDIA/skills guides across every NVIDIA domain
(CUDA, TensorRT-LLM, Triton, NeMo, Isaac, VSS, Warp, TileGym, Run:ai, BioNeMo, TAO, DOCA, NVFlare).
"""
from __future__ import annotations

from plugins._nvidia_skills_index import run_pack_plugin

PLUGIN = {
    "name": "nvidia_skills",
    "description": (
        "Access all 536 official NVIDIA AI & GPU engineering skills (CUDA, TensorRT-LLM, "
        "Triton Inference Server, NeMo, Isaac, Cosmos, VSS video AI, Warp, TileGym, Run:ai, "
        "RTX Remix, Sionna, and all NVIDIA plugin packs). Search skills, read a skill guide, "
        "or apply a skill to solve a user task."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'list_packs', 'search', 'read_skill', 'apply_skill', 'rebuild_index'.",
            },
            "query": {
                "type": "STRING",
                "description": "Keyword or skill name (e.g. 'trtllm', 'triton', 'warp', 'vss', 'cuda').",
            },
            "task": {
                "type": "STRING",
                "description": "Specific engineering task to solve using the matched NVIDIA skill (for 'apply_skill').",
            },
            "pack": {
                "type": "STRING",
                "description": "Optional pack filter: 'nvidia-skills', 'nvidia-bionemo', 'nvidia-tao-toolkit', 'nvidia-doca', 'nvidia-nvflare'.",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return run_pack_plugin(parameters, pack="", label="NVIDIA Skills", player=player)
