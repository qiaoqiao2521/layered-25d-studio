"""Generic Physical Flow Card pipeline (Blender Cycles + Offline Interactive HTML)."""

from .particle_sim import bake_particles
from .prepare_art import prepare_card_art
from .spec import FlowCardSpec

__all__ = ["FlowCardSpec", "bake_particles", "prepare_card_art"]
