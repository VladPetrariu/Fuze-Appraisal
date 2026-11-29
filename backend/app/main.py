"""The Fuze Appraisals API: error handlers and routes.

Every /v1 route depends on current_user and declares a response_model, so FastAPI checks each
answer against the schemas the app decodes. /v1/listing/read reads the screenshot with Claude
(#6), /v1/precheck prices the car and says what to check (#7), and /v1/appraisal runs the
appraisal as a job the app polls (#9).

The appraisal jobs live in this process's memory, so run one uvicorn worker (the default).
"""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import current_user
from .auth import appraisal_allowance, lookup_allowance  # the daily caps (#12)
from .errors import ApiError, describe_validation_errors, error_response
from .routers.auth import router as auth_router
from .schemas import AppraisalJob, CarCheck, JobCreated, ListingDetails, Precheck
from .services import appraisal, condition, listing, pricing
from .services import precheck as precheck_service
from .uploads import UploadSizeLimit, image_media_type

logger = logging.getLogger("fuze")
# uvicorn sets up only its own loggers. This shows the app's info lines too, such as how long a
# listing read took. They never hold request bodies.
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
# httpx logs every request URL at INFO, and a vPIC decode's URL holds the buyer's full VIN. Keep
# it quiet even if a host turns on INFO logging for everything.
logging.getLogger("httpx").setLevel(logging.WARNING)

app = FastAPI(title="Fuze Appraisals API", version="0.1.0")
app.add_middleware(UploadSizeLimit)

# Errors. No route may answer with FastAPI's default {"detail": ...} shape.


@app.exception_handler(ApiError)
async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response("invalid_input", describe_validation_errors(exc.errors()))


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # Unknown paths (404) and wrong methods (405) keep their status. The contract has no
    # not-found code, so they use invalid_input, which the app shows as a server message.
    code = "internal" if exc.status_code >= 500 else "invalid_input"
    return error_response(code, str(exc.detail), status_code=exc.status_code)


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Log the traceback and the route, never the request body: it can hold photos and ads.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return error_response("internal", "Something went wrong on our side. Try again.")


# Routes


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


# POST /v1/auth/apple (#12) is on its own router, without the current_user dependency.
app.include_router(auth_router)

v1 = APIRouter(prefix="/v1", dependencies=[Depends(current_user)])


@v1.post("/listing/read", response_model=ListingDetails, dependencies=[Depends(lookup_allowance)])
async def read_listing(screenshot: Annotated[list[UploadFile], File()]) -> ListingDetails:
    """Read the ad's fields with Claude from one to three screenshots of the same ad, in order,
    each sent as a `screenshot` part (JPEG or PNG, up to 5 MB each). A Marketplace ad usually
    takes two. The images stay in memory for this request and are never stored or logged."""
    if len(screenshot) > listing.MAX_SCREENSHOTS:
        raise ApiError("invalid_input", listing.TOO_MANY_SCREENSHOTS)
    screenshots = []
    for part in screenshot:
        data = await part.read(listing.MAX_IMAGE_BYTES + 1)
        media_type = image_media_type(part.content_type, data)
        if media_type is None or len(data) > listing.MAX_IMAGE_BYTES:
            raise ApiError("invalid_input", listing.INVALID_SCREENSHOT)
        screenshots.append(listing.Screenshot(data, media_type))
    return await listing.read_listing(screenshots)


@v1.post("/precheck", response_model=Precheck, dependencies=[Depends(lookup_allowance)])
async def precheck(listing: ListingDetails) -> Precheck:
    """The price range, past ads, owner complaints, recalls and what to check for this listing.
    No verdict: the app works it out from the range."""
    return await precheck_service.build_precheck(listing)


# The listing fields an appraisal needs, as the error message names them.
APPRAISAL_FIELDS = {"year": "year", "make": "make", "model": "model", "kilometres": "kilometres",
                    "askingPrice": "asking price"}


def _blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


@v1.post("/appraisal", response_model=JobCreated, status_code=202, dependencies=[Depends(appraisal_allowance)])
async def start_appraisal(
    request: Request,
    check: Annotated[str, Form(description="The CarCheck as a JSON string")],
    photo0: Annotated[UploadFile | None, File(description="Front")] = None,
    photo1: Annotated[UploadFile | None, File(description="Back")] = None,
    photo2: Annotated[UploadFile | None, File(description="Front left tire")] = None,
    photo3: Annotated[UploadFile | None, File(description="Left side")] = None,
    photo4: Annotated[UploadFile | None, File(description="Right side")] = None,
    photo5: Annotated[UploadFile | None, File(description="Dashboard")] = None,
    photo6: Annotated[UploadFile | None, File(description="Engine bay")] = None,
    photo7: Annotated[UploadFile | None, File(description="Interior")] = None,
) -> JobCreated:
    """Start an appraisal of a check and its walk-around photos: photo0 to photo7 in
    WalkAroundShot.all order, JPEG, up to 5 MB each. A skipped shot is simply missing.

    Answers 202 with a job to poll at GET /v1/appraisal/{jobId}. The photos stay in this
    process's memory until the job ends, and are never stored or logged.
    """
    try:
        car_check = CarCheck.model_validate_json(check)
    except ValidationError as exc:
        raise ApiError("invalid_input", describe_validation_errors(exc.errors(), prefix="check")) from None
    listing_details = car_check.listing
    missing = [label for name, label in APPRAISAL_FIELDS.items() if _blank(getattr(listing_details, name))]
    if missing:
        raise ApiError("invalid_input", f"Add the {pricing._listed(missing)} to appraise this car.")
    pricing.listing_inputs(listing_details)  # an impossible year or kilometres is invalid_input too

    form = await request.form()  # already parsed for the parameters above, so this reads no more
    file_parts = [(name, value) for name, value in form.multi_items() if not isinstance(value, str)]
    names = [name for name, _ in file_parts]
    if len(file_parts) > condition.MAX_PHOTOS or len(set(names)) < len(names):
        raise ApiError("invalid_input", condition.TOO_MANY_PHOTOS)

    photos: dict[int, condition.Photo] = {}
    for index, part in enumerate((photo0, photo1, photo2, photo3, photo4, photo5, photo6, photo7)):
        if part is None:
            continue
        data = await part.read(condition.MAX_PHOTO_BYTES + 1)
        if not data:  # an empty part counts as a skipped shot
            continue
        media_type = image_media_type(part.content_type, data)
        if media_type is None or len(data) > condition.MAX_PHOTO_BYTES:
            raise ApiError("invalid_input", condition.INVALID_PHOTO)
        photos[index] = condition.Photo(data, media_type)
    return JobCreated(jobId=appraisal.start(car_check, photos))


@v1.get("/appraisal/{job_id}", response_model=AppraisalJob)
def get_appraisal(job_id: UUID) -> AppraisalJob:
    """Where an appraisal job is: queued, running, done (with the report) or failed (with the
    error). Jobs are kept for 30 minutes after they start."""
    job = appraisal.find(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="That appraisal isn't here any more. Run the check again.")
    return job.view()


app.include_router(v1)
