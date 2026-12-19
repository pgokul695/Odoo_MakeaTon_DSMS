import copy
import json
import time
from pathlib import Path
from typing import Literal

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[2]


class FixtureStore:
    """In-memory deterministic synthetic fixture store with resettable simulation overrides."""

    def __init__(self) -> None:
        self.fault_mode: Literal["none", "timeout", "server_error", "unavailable"] = "none"
        self.vehicles: dict[str, dict] = {}
        self.driving_licences: dict[str, dict] = {}
        self.learner_licences: dict[str, dict] = {}
        self.applications: dict[str, dict] = {}
        self.appointments: dict[str, dict] = {}
        self.challans_by_vehicle: dict[str, list[dict]] = {}
        self.reset()

    def reset(self) -> None:
        self.fault_mode = "none"
        self.vehicles = copy.deepcopy(
            json.loads((ROOT / "fixtures/vehicles.json").read_text())
        )
        licences = json.loads((ROOT / "fixtures/licences.json").read_text())
        self.driving_licences = copy.deepcopy(licences["driving_licences"])
        self.learner_licences = copy.deepcopy(licences["learner_licences"])
        self.applications = copy.deepcopy(licences["applications"])
        self.appointments = copy.deepcopy(licences["appointments"])
        self.challans_by_vehicle = copy.deepcopy(
            json.loads((ROOT / "fixtures/challans.json").read_text())
        )

    def check_fault(self) -> None:
        if self.fault_mode == "timeout":
            time.sleep(0.25)
            raise HTTPException(504, "Simulated upstream timeout")
        if self.fault_mode == "server_error":
            raise HTTPException(500, "Simulated upstream internal error")
        if self.fault_mode == "unavailable":
            raise HTTPException(503, "Simulated upstream service unavailable")


store = FixtureStore()
