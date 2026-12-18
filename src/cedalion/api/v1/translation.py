"""Translation and clinical validation REST endpoints."""

from fastapi import APIRouter, Depends

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.schemas.translation import (
    TranslateToISLRequest,
    TranslateToISLResponse,
    ValidateTranslationRequest,
    ValidateTranslationResponse,
)

router = APIRouter(tags=["translation"])


@router.post(
    "/translate-to-isl",
    response_model=TranslateToISLResponse,
    summary="Convert doctor English text to ISL glosses and Sign Kit steps",
)
async def translate_to_isl(
    payload: TranslateToISLRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> TranslateToISLResponse:
    conversion = container.text_to_isl.convert(payload.text)
    animations, coverage = container.signkit_adapter.map_glosses(conversion.glosses)

    warnings: list[str] = []
    if not container.signkit_adapter.is_ready:
        warnings.append(
            "Sign Kit animation manifest is not loaded yet; high-contrast captions and fallback flags are returned."
        )
    elif coverage < 1.0:
        warnings.append(
            f"Some glosses lack Sign Kit animations (coverage={coverage:.0%}); safe caption fallback enabled."
        )

    return TranslateToISLResponse(
        source_text=payload.text,
        isl_glosses=conversion.glosses,
        sov_structure=conversion.sov_structure,
        animations=animations,
        coverage_ratio=coverage,
        signkit_ready=container.signkit_adapter.is_ready,
        high_contrast_caption=conversion.high_contrast_caption,
        warnings=warnings,
    )


@router.post(
    "/validate-translation",
    response_model=ValidateTranslationResponse,
    summary="Validate confidence and patient confirmation for a clinical ISL translation",
)
async def validate_translation(
    payload: ValidateTranslationRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> ValidateTranslationResponse:
    return container.safety_guard.validate_translation(payload)
