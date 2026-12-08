"""Settings from .env, turned into the PlanConfig the solver functions take as an argument.

The solver never reads the environment itself: callers pass a PlanConfig, so tests and the
evaluation can build one directly. PlanConfig's defaults are the single source of truth.
"""

from dataclasses import dataclass
from functools import cache

from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class PlanConfig:
    prep: int = 10  # ready_at = placed_at + prep
    service: int = 3  # handoff minutes at each stop
    load_run: int = 5  # loading minutes per run
    load_order: int = 1  # extra loading minutes per order
    fridge_limit: int = 60  # the letter's refrigerated limit
    fridge_buffer: int = 10  # the planner aims for limit - buffer: chosen by eval/sweeps.py
    promise_slack: int = 30  # cushion in promised_by: measured by eval/sweeps.py
    max_passes: int = 50  # cap on improvement passes


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    osrm_url: str = "http://localhost:5000"  # docker compose sets http://osrm:5000 for app
    prep_minutes: int = PlanConfig.prep
    service_minutes: int = PlanConfig.service
    load_run_minutes: int = PlanConfig.load_run
    load_order_minutes: int = PlanConfig.load_order
    fridge_limit_minutes: int = PlanConfig.fridge_limit
    fridge_buffer_minutes: int = PlanConfig.fridge_buffer
    promise_slack_minutes: int = PlanConfig.promise_slack
    max_passes: int = PlanConfig.max_passes

    def plan_config(self) -> PlanConfig:
        return PlanConfig(
            prep=self.prep_minutes,
            service=self.service_minutes,
            load_run=self.load_run_minutes,
            load_order=self.load_order_minutes,
            fridge_limit=self.fridge_limit_minutes,
            fridge_buffer=self.fridge_buffer_minutes,
            promise_slack=self.promise_slack_minutes,
            max_passes=self.max_passes,
        )


@cache
def get_settings() -> Settings:
    """Read .env once per process."""
    return Settings()
