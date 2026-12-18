"""Patient-scoped persistent FAISS CPU Vector RAG with Sentence Transformer embeddings."""

from __future__ import annotations

import hashlib
import json
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import numpy as np

from cedalion.agents.schemas import FollowupRecord, MedicalMemoRecord, RagHit, TranscriptSegment
from cedalion.core.exceptions import AuthorizationError
from cedalion.core.security import AuthContext

_HISTORY_CUE_WORDS = (
    "previous",
    "last visit",
    "earlier",
    "history",
    "before",
    "prior",
    "allergy",
    "allergic",
    "last time",
    "past memo",
    "continue",
    "stopped",
    "report",
    "follow-up",
    "follow up",
)


def should_retrieve_rag(segments: list[TranscriptSegment]) -> bool:
    """Skip RAG when the transcript has no historical or continuity cues (saves tokens & latency)."""
    joined = " ".join(s.text.lower() for s in segments)
    return any(cue in joined for cue in _HISTORY_CUE_WORDS)


class EmbeddingProvider(ABC):
    """Abstract dense embedding provider for FAISS indexing and search."""

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @abstractmethod
    def embed(self, texts: list[str]) -> np.ndarray:
        """Return L2-normalized float32 embeddings of shape (N, D)."""


class SentenceTransformerEmbeddingProvider(EmbeddingProvider):
    """Local sentence-transformers/all-MiniLM-L6-v2 embedder (lazy loaded)."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        self._model_name = model_name
        self._model: Any = None
        self._dim = 384
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _ensure_model(self) -> Any:
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    try:
                        self._model = SentenceTransformer(
                            self._model_name,
                            device="cpu",
                            local_files_only=True,
                        )
                    except Exception:
                        self._model = SentenceTransformer(self._model_name, device="cpu")
                    dim = (
                        self._model.get_embedding_dimension()
                        if hasattr(self._model, "get_embedding_dimension")
                        else self._model.get_sentence_embedding_dimension()
                    )
                    if isinstance(dim, int) and dim > 0:
                        self._dim = dim
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dim), dtype="float32")
        model = self._ensure_model()
        vecs = model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(vecs, dtype="float32")


class DeterministicHashEmbeddingProvider(EmbeddingProvider):
    """Zero-download deterministic token-hash embedder for unit tests."""

    def __init__(self, dimension: int = 128) -> None:
        self._dim = dimension

    @property
    def dimension(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dim), dtype="float32")
        mat = np.zeros((len(texts), self._dim), dtype="float32")
        for row_idx, txt in enumerate(texts):
            tokens = [t.strip(".,!?;:()[]{}\"'").lower() for t in txt.split()]
            for tok in tokens:
                if not tok:
                    continue
                digest = hashlib.sha256(tok.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "big") % self._dim
                mat[row_idx, idx] += 1.0
            norm = float(np.linalg.norm(mat[row_idx]))
            if norm > 0:
                mat[row_idx] /= norm
        return mat


class PatientScopedVectorRAG:
    """Persistent per-patient FAISS IndexFlatIP store indexing ONLY doctor-approved records."""

    def __init__(
        self,
        *,
        rag_dir: Path,
        embedder: EmbeddingProvider,
        default_top_k: int = 3,
        min_score: float = 0.25,
    ) -> None:
        self.rag_dir = Path(rag_dir)
        self.rag_dir.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self.default_top_k = default_top_k
        self.min_score = min_score
        self._lock = threading.RLock()

    @staticmethod
    def authorize_patient_access(user: AuthContext | None, patient_id: str) -> None:
        """Enforce patient ownership or clinician authorization before RAG access."""
        if user is None or user.auth_mode == "disabled":
            return
        if user.role in {"doctor", "clinician", "admin"}:
            return
        if user.role == "patient" and user.uid == patient_id:
            return
        raise AuthorizationError(
            "Caller is not authorized to access this patient's RAG index.",
            details={"patient_id": patient_id},
        )

    def _patient_dir(self, patient_id: str) -> Path:
        safe_id = hashlib.sha256(patient_id.encode("utf-8")).hexdigest()[:24]
        pdir = self.rag_dir / safe_id
        pdir.mkdir(parents=True, exist_ok=True)
        return pdir

    def _load_patient_docs(self, patient_id: str) -> list[dict[str, Any]]:
        meta_path = self._patient_dir(patient_id) / "docs.json"
        if not meta_path.is_file():
            return []
        return json.loads(meta_path.read_text(encoding="utf-8"))

    def _rebuild_and_save(self, patient_id: str, docs: list[dict[str, Any]]) -> None:
        import faiss

        pdir = self._patient_dir(patient_id)
        meta_path = pdir / "docs.json"
        index_path = pdir / "index.faiss"

        meta_path.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")
        if not docs:
            if index_path.exists():
                index_path.unlink()
            return

        texts = [d["text"] for d in docs]
        vectors = self.embedder.embed(texts)
        dim = int(vectors.shape[1]) if vectors.ndim == 2 and vectors.shape[0] > 0 else self.embedder.dimension
        index = faiss.IndexFlatIP(dim)
        index.add(vectors)
        faiss.write_index(index, str(index_path))

    def index_approved_document(
        self,
        *,
        doc_id: str,
        patient_id: str,
        consultation_id: str,
        record_type: str,
        text: str,
        approved_by_doctor: bool,
        metadata: dict[str, Any] | None = None,
        user: AuthContext | None = None,
    ) -> bool:
        """Index or update an approved record in the patient's isolated FAISS index."""
        self.authorize_patient_access(user, patient_id)
        if not approved_by_doctor:
            raise ValueError("Unapproved clinical records must never be indexed in Vector RAG.")

        clean_text = text.strip()
        if not clean_text:
            return False

        content_hash = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
        with self._lock:
            docs = self._load_patient_docs(patient_id)
            for existing in docs:
                if existing["doc_id"] == doc_id and existing["content_hash"] == content_hash:
                    return False  # duplicate content unchanged
                if existing["content_hash"] == content_hash and existing["doc_id"] != doc_id:
                    return False  # duplicate content prevention

            # Update existing doc_id if text changed, otherwise append
            docs = [d for d in docs if d["doc_id"] != doc_id]
            docs.append(
                {
                    "doc_id": doc_id,
                    "patient_id": patient_id,
                    "consultation_id": consultation_id,
                    "record_type": record_type,
                    "text": clean_text,
                    "content_hash": content_hash,
                    "metadata": metadata or {},
                }
            )
            self._rebuild_and_save(patient_id, docs)
            return True

    def index_approved_memo_and_followups(
        self,
        *,
        memo: MedicalMemoRecord,
        followups: list[FollowupRecord],
        user: AuthContext | None = None,
    ) -> int:
        """Index doctor-approved memo and follow-ups for future longitudinal care."""
        if not memo.approved_by_doctor:
            raise ValueError("Memo must be approved by a doctor before RAG indexing.")
        count = 0
        if self.index_approved_document(
            doc_id=f"memo:{memo.id}",
            patient_id=memo.patient_id,
            consultation_id=memo.consultation_id,
            record_type="approved_memo",
            text=memo.formatted_text,
            approved_by_doctor=True,
            metadata={"memo_id": memo.id, "source_segments": memo.source_segment_ids},
            user=user,
        ):
            count += 1

        for fu in followups:
            if not fu.approved_by_doctor:
                continue
            fu_text = (
                f"Follow-up ({fu.urgency}): {fu.purpose}. "
                f"Target date: {fu.resolved_date or fu.target_date_expression or 'TBD'}. "
                f"Tests: {', '.join(fu.tests_ordered) if fu.tests_ordered else 'none'}."
            )
            if self.index_approved_document(
                doc_id=f"followup:{fu.id}",
                patient_id=fu.patient_id,
                consultation_id=fu.consultation_id,
                record_type="approved_followup",
                text=fu_text,
                approved_by_doctor=True,
                metadata={"followup_id": fu.id, "status": fu.status},
                user=user,
            ):
                count += 1
        return count

    def delete_document(
        self,
        *,
        patient_id: str,
        doc_id: str,
        user: AuthContext | None = None,
    ) -> bool:
        self.authorize_patient_access(user, patient_id)
        with self._lock:
            docs = self._load_patient_docs(patient_id)
            next_docs = [d for d in docs if d["doc_id"] != doc_id]
            if len(next_docs) == len(docs):
                return False
            self._rebuild_and_save(patient_id, next_docs)
            return True

    def search(
        self,
        *,
        patient_id: str,
        query: str,
        top_k: int | None = None,
        min_score: float | None = None,
        user: AuthContext | None = None,
    ) -> list[RagHit]:
        """Retrieve patient-scoped approved documents above relevance threshold."""
        self.authorize_patient_access(user, patient_id)
        clean_query = query.strip()
        if not clean_query:
            return []

        import faiss

        k = top_k or self.default_top_k
        threshold = self.min_score if min_score is None else min_score

        with self._lock:
            pdir = self._patient_dir(patient_id)
            index_path = pdir / "index.faiss"
            docs = self._load_patient_docs(patient_id)
            if not docs or not index_path.is_file():
                return []

            index = faiss.read_index(str(index_path))
            qvec = self.embedder.embed([clean_query])
            actual_k = min(k, len(docs))
            scores, indices = index.search(qvec, actual_k)

            hits: list[RagHit] = []
            for score, idx in zip(scores[0], indices[0]):
                if idx < 0 or idx >= len(docs):
                    continue
                if float(score) < threshold:
                    continue
                doc = docs[idx]
                if doc["patient_id"] != patient_id:
                    continue
                hits.append(
                    RagHit(
                        doc_id=doc["doc_id"],
                        record_type=doc["record_type"],
                        consultation_id=doc["consultation_id"],
                        snippet=doc["text"][:450],
                        score=round(float(score), 4),
                        metadata=doc.get("metadata", {}),
                    )
                )
            return hits

    def document_count(self, patient_id: str | None = None) -> int:
        if patient_id is not None:
            return len(self._load_patient_docs(patient_id))
        total = 0
        for child in self.rag_dir.iterdir():
            meta = child / "docs.json"
            if meta.is_file():
                total += len(json.loads(meta.read_text(encoding="utf-8")))
        return total

    def status(self) -> dict[str, Any]:
        return {
            "backend": "faiss-cpu",
            "embedding_model": getattr(self.embedder, "model_name", type(self.embedder).__name__),
            "total_indexed_documents": self.document_count(),
            "top_k": self.default_top_k,
            "min_score": self.min_score,
            "patient_isolated": True,
        }
