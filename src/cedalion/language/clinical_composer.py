"""Combine ISL recognition, body pointing, sensory selection, and 3D body selection into clinical English."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class ClinicalMessage:
    recognised_glosses: list[str] = field(default_factory=list)
    reconstructed_english: str = ""
    detected_body_part: str | None = None
    side: Literal["left", "right", "center", "unknown"] = "unknown"
    selected_3d_location: str | None = None
    symptom_category: str | None = None
    sensory_category: str | None = None
    patient_confirmed: bool = False
    confidence: float = 0.0
    combined_english: str = ""
    needs_clarification: bool = False
    clarification_prompt: str | None = None


def compose_clinical_message(
    *,
    recognised_glosses: list[str] | None = None,
    reconstructed_english: str = "",
    detected_body_part: str | None = None,
    side: Literal["left", "right", "center", "unknown"] = "unknown",
    selected_3d_location: str | None = None,
    symptom_category: str | None = None,
    sensory_category: str | None = None,
    patient_confirmed: bool = False,
    confidence: float = 0.0,
) -> ClinicalMessage:
    """Safely combine multimodal patient inputs without inventing symptoms or dropping negation."""
    glosses = [g.strip().upper() for g in (recognised_glosses or []) if g.strip()]
    location = (selected_3d_location or detected_body_part or "").strip().lower() or None

    # Preserve negation explicitly
    has_negation = any(g in ("NO", "NOT", "NONE", "NEVER") for g in glosses) or (
        "no " in reconstructed_english.lower() or "don't" in reconstructed_english.lower() or "not " in reconstructed_english.lower()
    )

    if sensory_category and patient_confirmed:
        sense_map = {
            "Sight / vision": "difficulty with vision",
            "Hearing": "difficulty hearing",
            "Smell": "difficulty with smell",
            "Taste": "difficulty with taste",
        }
        phrase = sense_map.get(sensory_category, f"a {sensory_category.lower()} issue")
        if has_negation:
            combined = f"Patient reports no {phrase}."
        else:
            combined = f"Patient reports {phrase}."
        return ClinicalMessage(
            recognised_glosses=glosses,
            reconstructed_english=reconstructed_english,
            detected_body_part=detected_body_part,
            side=side,
            selected_3d_location=selected_3d_location,
            symptom_category=symptom_category,
            sensory_category=sensory_category,
            patient_confirmed=True,
            confidence=confidence,
            combined_english=combined,
            needs_clarification=False,
        )

    if location is not None:
        loc_label = location.replace("_", " / ")
        side_prefix = f"{side} " if side in ("left", "right") else ""
        if symptom_category and patient_confirmed:
            if has_negation:
                combined = f"Patient reports no {symptom_category.lower()} in the {side_prefix}{loc_label} area."
            else:
                combined = f"Patient reports {symptom_category.lower()} in the {side_prefix}{loc_label} area."
            return ClinicalMessage(
                recognised_glosses=glosses,
                reconstructed_english=reconstructed_english,
                detected_body_part=detected_body_part,
                side=side,
                selected_3d_location=selected_3d_location,
                symptom_category=symptom_category,
                sensory_category=sensory_category,
                patient_confirmed=True,
                confidence=confidence,
                combined_english=combined,
                needs_clarification=False,
            )
        combined = f"Patient indicated the {side_prefix}{loc_label} area. Symptom not yet specified."
        return ClinicalMessage(
            recognised_glosses=glosses,
            reconstructed_english=reconstructed_english,
            detected_body_part=detected_body_part,
            side=side,
            selected_3d_location=selected_3d_location,
            symptom_category=symptom_category,
            sensory_category=sensory_category,
            patient_confirmed=patient_confirmed,
            confidence=confidence,
            combined_english=combined,
            needs_clarification=True,
            clarification_prompt=f"Please confirm the symptom for the {side_prefix}{loc_label} area.",
        )

    if reconstructed_english.strip():
        return ClinicalMessage(
            recognised_glosses=glosses,
            reconstructed_english=reconstructed_english,
            detected_body_part=None,
            side=side,
            selected_3d_location=None,
            symptom_category=symptom_category,
            sensory_category=sensory_category,
            patient_confirmed=patient_confirmed,
            confidence=confidence,
            combined_english=reconstructed_english.strip(),
            needs_clarification=confidence < 0.55 or not patient_confirmed,
            clarification_prompt=None if (confidence >= 0.55 and patient_confirmed) else "Please confirm the recognised message.",
        )

    return ClinicalMessage(
        recognised_glosses=glosses,
        reconstructed_english="",
        confidence=confidence,
        combined_english="",
        needs_clarification=True,
        clarification_prompt="No clear sign or body location detected. Please sign again or use the 3D body selector.",
    )
