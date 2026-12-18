"""RAG retriever interface for approved clinical vocabulary and patient education."""

from __future__ import annotations

from cedalion.schemas.common import ComponentReadiness, ComponentStatus


class ClinicalRAGRetriever:
    """Placeholder-free retriever contract; vector store populated in Phase 8."""

    def __init__(self) -> None:
        self._index_loaded = False

    def query(self, query_text: str, top_k: int = 3) -> list[dict[str, str]]:
        if not self._index_loaded or not query_text.strip():
            return []
        return []

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="clinical_rag",
            status=ComponentStatus.READY if self._index_loaded else ComponentStatus.NOT_LOADED,
            phase="Phase 8",
            detail=(
                "Clinical RAG vector store loaded."
                if self._index_loaded
                else "Clinical RAG index not built yet; scheduled for Phase 8."
            ),
        )
