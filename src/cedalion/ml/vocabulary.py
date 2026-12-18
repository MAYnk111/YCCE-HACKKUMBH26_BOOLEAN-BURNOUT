"""Gloss vocabulary management for isolated and continuous ISL CTC recognition."""

from __future__ import annotations

import json
from pathlib import Path

BLANK_TOKEN = "<BLANK>"
UNK_TOKEN = "<UNK>"
BLANK_ID = 0
UNK_ID = 1


class SignVocabulary:
    """Bidirectional mapping between canonical uppercase ISL glosses and integer IDs."""

    def __init__(self, tokens: list[str] | None = None) -> None:
        self._id_to_token: list[str] = [BLANK_TOKEN, UNK_TOKEN]
        self._token_to_id: dict[str, int] = {BLANK_TOKEN: BLANK_ID, UNK_TOKEN: UNK_ID}
        if tokens:
            for tok in tokens:
                self.add_token(tok)

    def add_token(self, token: str) -> int:
        norm = token.strip().upper()
        if not norm or norm in {BLANK_TOKEN, UNK_TOKEN}:
            return self._token_to_id.get(norm, UNK_ID)
        if norm not in self._token_to_id:
            idx = len(self._id_to_token)
            self._id_to_token.append(norm)
            self._token_to_id[norm] = idx
        return self._token_to_id[norm]

    def __len__(self) -> int:
        return len(self._id_to_token)

    @property
    def num_classes(self) -> int:
        """Total output classes including <BLANK> (0) and <UNK> (1)."""
        return len(self._id_to_token)

    def encode(self, glosses: list[str]) -> list[int]:
        return [self._token_to_id.get(g.strip().upper(), UNK_ID) for g in glosses if g.strip()]

    def decode_ids(self, ids: list[int], *, skip_special: bool = True) -> list[str]:
        out: list[str] = []
        for idx in ids:
            if 0 <= idx < len(self._id_to_token):
                tok = self._id_to_token[idx]
                if skip_special and idx in (BLANK_ID, UNK_ID):
                    continue
                out.append(tok)
        return out

    def id_to_token(self, idx: int) -> str:
        if 0 <= idx < len(self._id_to_token):
            return self._id_to_token[idx]
        return UNK_TOKEN

    def token_to_id(self, token: str) -> int:
        return self._token_to_id.get(token.strip().upper(), UNK_ID)

    def to_dict(self) -> dict[str, object]:
        return {"tokens": self._id_to_token[2:]}

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "SignVocabulary":
        tokens = [str(t) for t in data.get("tokens", [])]
        return cls(tokens=tokens)

    def save_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load_json(cls, path: Path) -> "SignVocabulary":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))

    @classmethod
    def from_include_label_map(cls, label_map_path: Path) -> "SignVocabulary":
        raw = json.loads(label_map_path.read_text(encoding="utf-8"))
        sorted_tokens = [k for k, _ in sorted(raw.items(), key=lambda kv: kv[1])]
        return cls(tokens=sorted_tokens)
