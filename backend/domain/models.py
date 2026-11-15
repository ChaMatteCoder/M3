"""Modelo interno comum do M3 (independente dos nomes de campos externos)."""
from __future__ import annotations

from dataclasses import dataclass

CHANNELS = ("A", "B", "C")
QUANTITY = "current_rms"
UNIT = "A"


@dataclass(frozen=True, slots=True)
class Sample:
    channel: str
    value: float  # corrente RMS em amperes; zero é medição válida


@dataclass(frozen=True, slots=True)
class Measurement:
    mu_id: str
    node_id: str
    session_id: str
    sequence: int
    measured_at: str | None  # horário do produtor; None = desconhecido
    samples: tuple[Sample, ...]


@dataclass(frozen=True, slots=True)
class Reception:
    """Instantes de recepção no M3: monotônico (idades) e relógio de parede (eixo do gráfico)."""

    mono: float
    wall_ms: int
    origin: str
