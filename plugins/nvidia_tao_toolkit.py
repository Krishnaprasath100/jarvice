"""
JARVIS Plugin: NVIDIA TAO Toolkit Skills Pack (plugins/nvidia_tao_toolkit.py)
Covers TAO Vision AI training, fine-tuning, AutoML, DINOv3, Grounding DINO, Cosmos, and deployment.
"""
from __future__ import annotations

from plugins._nvidia_skills_index import run_pack_plugin

PLUGIN = {
    "name": "nvidia_tao_toolkit",
    "description": (
        "NVIDIA TAO Toolkit plugin pack: computer vision model training, fine-tuning "
        "(DINOv3, Grounding DINO, RT-DETR, SegFormer, Depth Anything V2, Cosmos), AutoML, "
        "dataset conversion, and TAO deployment skills."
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
                "description": "TAO skill name or keyword (e.g. 'dinov3', 'automl', 'rtdetr', 'dataset', 'cosmos').",
            },
            "task": {
                "type": "STRING",
                "description": "Specific TAO Toolkit task to complete (for 'apply_skill').",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    return run_pack_plugin(parameters, pack="nvidia-tao-toolkit", label="NVIDIA TAO Toolkit", player=player)
