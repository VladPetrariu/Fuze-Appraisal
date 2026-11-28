"""The API contract: one Pydantic model per Swift type that crosses the wire.

Field names are the Swift property names in ios/FuzeAppraisals/Models/Models.swift (camelCase),
so the JSON matches with no aliases. tests/test_contract.py reads Models.swift and fails if a
field name or its optionality drifts.

Rules that keep the app decoding:
- Swift's synthesized decoding needs every non-optional key, even when the Swift property has a
  default. So every PastAd, CheckItem and InspectionStep carries an `id`, and every
  ListingDetails string goes out as a string, never missing and never null.
- Computed Swift properties (title, shortTitle, isComplete, isTruck, isThin, isDone) and
  Verdict are never sent; the app works them out itself.
- Money is whole CAD in 2026 dollars, distances whole km, dates ISO 8601.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class ListingDetails(BaseModel):
    year: int | None = None
    make: str = ""
    model: str = ""
    trim: str = ""
    kilometres: int | None = None
    askingPrice: int | None = None
    seller: str = "Private"  # "Private" or "Dealer"
    location: str = ""


class PriceRange(BaseModel):
    p10: int
    p25: int
    p50: int
    p75: int
    p90: int


class PastAd(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    title: str
    kilometres: int
    price: int


class ComplaintSummary(BaseModel):
    total: int
    topArea: str
    topAreaCount: int


class StandardCheck(BaseModel):
    symbol: str  # an SF Symbol name, e.g. "circle.circle"
    title: str
    detail: str


class Precheck(BaseModel):
    range: PriceRange
    comparableCount: int
    pastAds: list[PastAd]
    complaints: ComplaintSummary | None = None  # null = no NHTSA complaint records found
    recalls: int
    testDrive: list[str]
    questions: list[str]
    standardChecks: list[StandardCheck]


class CheckItem(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    state: Literal["passed", "warning", "failed"]
    title: str
    detail: str = ""


class RedFlag(BaseModel):
    title: str
    detail: str
    # The odometer red flag's photo reading and the range repriced at it. Null for a VIN red
    # flag, which has no photo reading; the app hides that price row then.
    photoKilometres: int | None = None
    repricedLow: int | None = None
    repricedHigh: int | None = None


class InspectionStep(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    source: Literal["model", "photos", "recall", "standard"]
    title: str
    detail: str
    reason: str


class Report(BaseModel):
    offer: int | None = None  # null when a red flag means "hold your offer"
    privateLow: int
    privateHigh: int
    tradeInLow: int
    tradeInHigh: int
    condition: str
    checks: list[CheckItem]
    similarCars: list[str]
    redFlag: RedFlag | None = None
    inspectionGuide: list[InspectionStep] | None = None


class CarCheck(BaseModel):
    id: UUID
    createdAt: datetime
    listing: ListingDetails
    step: int  # CheckStep raw value: 1 listing ... 6 walkAround, 7 checking, 8 report
    precheck: Precheck | None = None
    vin: str | None = None
    photosTaken: int = 0
    report: Report | None = None


class ErrorBody(BaseModel):
    code: str
    message: str


class JobCreated(BaseModel):
    jobId: UUID


class AppraisalJob(BaseModel):
    status: Literal["queued", "running", "done", "failed"]
    report: Report | None = None
    error: ErrorBody | None = None
