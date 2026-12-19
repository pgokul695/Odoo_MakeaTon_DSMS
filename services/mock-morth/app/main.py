from pathlib import Path
import json
from fastapi import FastAPI, HTTPException
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "Mock MoRTH"


app = FastAPI(
    title=Settings(_env_file=".env").app_name,
    description="Synthetic demonstration only. Unofficial contract.",
)
vehicles = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures/vehicles.json").read_text()
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/vahan/vehicles/{registration_number}")
def lookup(registration_number: str):
    if registration_number not in vehicles:
        raise HTTPException(404, "Fixture unavailable")
    return vehicles[registration_number]
