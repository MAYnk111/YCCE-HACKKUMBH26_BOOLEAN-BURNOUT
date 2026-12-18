"""Consultation summary and confirmation-gated care memo endpoints."""

from fastapi import APIRouter, Depends

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.schemas.consultation import ConsultationSummaryRequest, ConsultationSummaryResponse

router = APIRouter(tags=["consultation"])


@router.post(
    "/consultation/summary",
    response_model=ConsultationSummaryResponse,
    summary="Generate structured consultation summary and confirmation-gated care tasks",
)
async def consultation_summary(
    payload: ConsultationSummaryRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> ConsultationSummaryResponse:
    return container.consultation_workflow.build_summary(payload)
