"""Government transport integration provider abstraction and Mock MoRTH client."""

import logging
from typing import Any, Protocol

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.core.security import correlation

logger = logging.getLogger(__name__)


class TransportIntegrationError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class NormalizedVehicle(BaseModel):
    registration_number: str
    registration_date: str | None = None
    registering_authority: str | None = None
    vehicle_class: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    fuel_type: str | None = None
    vehicle_status: str | None = None
    registration_valid_upto: str | None = None
    insurance_valid_upto: str | None = None
    puc_valid_upto: str | None = None
    fitness_valid_upto: str | None = None
    blacklisted: bool = False
    synthetic: bool = True


class NormalizedDrivingLicence(BaseModel):
    licence_number: str
    holder_name: str | None = None
    issue_date: str | None = None
    valid_upto: str | None = None
    vehicle_categories: list[str] = []
    licensing_authority: str | None = None
    status: str | None = None
    restrictions: list[str] = []
    synthetic: bool = True


class NormalizedLearnerLicence(BaseModel):
    learner_licence_number: str
    holder_name: str | None = None
    issue_date: str | None = None
    expiry_date: str | None = None
    vehicle_categories: list[str] = []
    licensing_authority: str | None = None
    status: str | None = None
    synthetic: bool = True


class NormalizedApplication(BaseModel):
    application_id: str
    applicant_name: str | None = None
    application_type: str | None = None
    vehicle_category: str | None = None
    status: str | None = None
    test_result: str | None = None
    appointment_id: str | None = None
    synthetic: bool = True


class NormalizedAppointment(BaseModel):
    appointment_id: str
    application_id: str | None = None
    appointment_date: str | None = None
    slot: str | None = None
    location: str | None = None
    test_type: str | None = None
    status: str | None = None
    synthetic: bool = True


class NormalizedChallan(BaseModel):
    challan_number: str
    registration_number: str
    violation_timestamp: str | None = None
    violation_location: str | None = None
    offence_code: str | None = None
    offence_description: str | None = None
    issuing_authority: str | None = None
    amount_paise: int = 0
    status: str | None = None
    payment_reference: str | None = None
    court_status: str | None = None
    synthetic: bool = True


class TransportProvider(Protocol):
    source_type: str
    provider_name: str

    def health(self) -> dict[str, Any]: ...
    def lookup_vehicle(self, registration_number: str) -> NormalizedVehicle: ...
    def lookup_driving_licence(
        self, licence_number: str, date_of_birth: str
    ) -> NormalizedDrivingLicence: ...
    def lookup_learner_licence(
        self, reference: str, date_of_birth: str
    ) -> NormalizedLearnerLicence: ...
    def get_application_status(self, application_id: str) -> NormalizedApplication: ...
    def get_appointment(self, appointment_id: str) -> NormalizedAppointment: ...
    def get_vehicle_challans(
        self, registration_number: str
    ) -> list[NormalizedChallan]: ...


class MockTransportProvider:
    """HTTP client adapter for the independent synthetic Mock MoRTH service."""

    source_type = "MOCK_MORTH"
    provider_name = "mock-morth"

    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float = 5.0,
        max_retries: int = 2,
        client: httpx.Client | None = None,
    ):
        self.base_url = (base_url or settings.morth_api_base_url).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._client = client

    def _request(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        rid = correlation.get()
        headers = {"X-Request-ID": str(rid)} if rid else {}
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                if self._client is not None:
                    resp = self._client.request(
                        method,
                        path,
                        headers=headers,
                        timeout=self.timeout_seconds,
                        **kwargs,
                    )
                else:
                    with httpx.Client(timeout=self.timeout_seconds) as c:
                        resp = c.request(method, url, headers=headers, **kwargs)

                if resp.status_code in (502, 503, 504) and attempt < self.max_retries:
                    continue
                if resp.status_code == 404:
                    raise TransportIntegrationError("Record not found in transport service", 404)
                if resp.status_code == 400:
                    detail = resp.json().get("detail", "Invalid lookup parameters")
                    raise TransportIntegrationError(str(detail), 400)
                if resp.status_code >= 500:
                    raise TransportIntegrationError(
                        "Transport service returned an upstream error", 502
                    )
                resp.raise_for_status()
                return resp.json()
            except TransportIntegrationError:
                raise
            except httpx.TimeoutException as exc:
                last_exc = exc
                logger.warning("Mock MoRTH timeout on %s (attempt %s)", path, attempt + 1)
                if attempt >= self.max_retries:
                    raise TransportIntegrationError("Transport service timed out", 504)
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                logger.warning("Mock MoRTH error on %s: %s", path, type(exc).__name__)
                if attempt >= self.max_retries:
                    raise TransportIntegrationError(
                        "Unable to reach transport service", 502
                    )
        raise TransportIntegrationError(f"Transport request failed: {last_exc}", 502)

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def lookup_vehicle(self, registration_number: str) -> NormalizedVehicle:
        reg = registration_number.strip().upper()
        data = self._request("GET", f"/api/v1/vahan/vehicles/{reg}")
        return NormalizedVehicle.model_validate(data)

    def lookup_driving_licence(
        self, licence_number: str, date_of_birth: str
    ) -> NormalizedDrivingLicence:
        data = self._request(
            "POST",
            "/api/v1/sarathi/dl/lookup",
            json={
                "licence_number": licence_number.strip().upper(),
                "date_of_birth": date_of_birth.strip(),
            },
        )
        return NormalizedDrivingLicence.model_validate(data)

    def lookup_learner_licence(
        self, reference: str, date_of_birth: str
    ) -> NormalizedLearnerLicence:
        data = self._request(
            "POST",
            "/api/v1/sarathi/ll/lookup",
            json={
                "licence_number": reference.strip().upper(),
                "date_of_birth": date_of_birth.strip(),
            },
        )
        return NormalizedLearnerLicence.model_validate(data)

    def get_application_status(self, application_id: str) -> NormalizedApplication:
        app_id = application_id.strip().upper()
        data = self._request("GET", f"/api/v1/sarathi/applications/{app_id}")
        return NormalizedApplication.model_validate(data)

    def get_appointment(self, appointment_id: str) -> NormalizedAppointment:
        apt_id = appointment_id.strip().upper()
        data = self._request("GET", f"/api/v1/sarathi/appointments/{apt_id}")
        return NormalizedAppointment.model_validate(data)

    def get_vehicle_challans(self, registration_number: str) -> list[NormalizedChallan]:
        reg = registration_number.strip().upper()
        data = self._request("GET", f"/api/v1/echallan/vehicles/{reg}")
        return [
            NormalizedChallan.model_validate(item)
            for item in data.get("challans", [])
        ]


def get_transport_provider() -> TransportProvider:
    return MockTransportProvider()


def health():
    return get_transport_provider().health()


if __name__ == "__main__":
    print(health())
