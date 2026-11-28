"""The Fuze Appraisals API: error handlers and routes.

Every /v1 route depends on current_user and declares a response_model, so FastAPI checks each
answer against the schemas the app decodes. /v1/listing/read reads the screenshot with Claude
(#6). The other routes answer with sample data for now: #7 replaces /v1/precheck, and #9
replaces the two appraisal routes.
"""

import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import sample_data
from .auth import current_user
from .errors import ApiError, describe_validation_errors, error_response
from .schemas import AppraisalJob, CarCheck, JobCreated, ListingDetails, Precheck
from .services import listing
from .uploads import UploadSizeLimit, image_media_type

logger = logging.getLogger("fuze")
# uvicorn sets up only its own loggers. This shows the app's info lines too, such as how long a
# listing read took. They never hold request bodies.
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)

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


# POST /v1/auth/apple (#12) goes on a separate router without the current_user dependency.
v1 = APIRouter(prefix="/v1", dependencies=[Depends(current_user)])


@v1.post("/listing/read", response_model=ListingDetails)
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


@v1.post("/precheck", response_model=Precheck)
def precheck(listing: ListingDetails) -> Precheck:
    """The price range and what to check for this listing. Sample answer until #7."""
    return sample_data.focus_precheck


@v1.post("/appraisal", response_model=JobCreated, status_code=202)
async def start_appraisal(
    check: Annotated[str, Form(description="The CarCheck as a JSON string")],
    photo0: Annotated[UploadFile | None, File()] = None,
    photo1: Annotated[UploadFile | None, File()] = None,
    photo2: Annotated[UploadFile | None, File()] = None,
    photo3: Annotated[UploadFile | None, File()] = None,
    photo4: Annotated[UploadFile | None, File()] = None,
    photo5: Annotated[UploadFile | None, File()] = None,
    photo6: Annotated[UploadFile | None, File()] = None,
    photo7: Annotated[UploadFile | None, File()] = None,
) -> JobCreated:
    """Start an appraisal of a check and its walk-around photos (photo0 to photo7, in
    WalkAroundShot.all order). Answers with a job to poll. Sample job until #9."""
    try:
        CarCheck.model_validate_json(check)
    except ValidationError as exc:
        raise ApiError("invalid_input", describe_validation_errors(exc.errors(), prefix="check")) from None
    return JobCreated(jobId=uuid4())


@v1.get("/appraisal/{job_id}", response_model=AppraisalJob)
def get_appraisal(job_id: UUID) -> AppraisalJob:
    """Where an appraisal job is. Always done with the sample report until #9."""
    return AppraisalJob(status="done", report=sample_data.focus_report)


app.include_router(v1)
