from __future__ import annotations

import hashlib
import os
from pathlib import Path

import chromadb
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

from src.config import RagConfig


class LocalSentenceTransformerEmbedding:
    def __init__(self, model: SentenceTransformer, model_ref: str) -> None:
        self.model = model
        self.model_ref = model_ref

    def __call__(self, input: list[str]) -> list[list[float]]:  # noqa: A002
        vectors = self.model.encode(input, normalize_embeddings=True)
        return vectors.tolist()

    def embed_documents(self, input: list[str]) -> list[list[float]]:  # noqa: A002
        return self.__call__(input)

    def embed_query(self, input: list[str] | str):  # noqa: A002
        if isinstance(input, str):
            vectors = self.model.encode([input], normalize_embeddings=True)
            return vectors.tolist()
        return self.__call__(input)

    def name(self) -> str:
        return f"local_sentence_transformer::{self.model_ref}"


class RagStore:
    def __init__(self, config: RagConfig, logger) -> None:
        self.config = config
        self.logger = logger
        self.client = chromadb.PersistentClient(path=self.config.persist_dir)
        model, model_ref = self._load_embedding_model()
        self.embedding_fn = LocalSentenceTransformerEmbedding(model, model_ref=model_ref)
        self.collection = self._get_or_rebuild_collection()

    def _get_or_rebuild_collection(self):
        try:
            return self.client.get_or_create_collection(
                name=self.config.collection_name,
                embedding_function=self.embedding_fn,
            )
        except ValueError as exc:
            msg = str(exc)
            if "Embedding function conflict" not in msg:
                raise
            self.logger.warning(
                "Chroma embedding function conflict detected for collection '%s'. "
                "Rebuilding collection with current local embedding function.",
                self.config.collection_name,
            )
            try:
                self.client.delete_collection(self.config.collection_name)
            except Exception:  # noqa: BLE001
                pass
            return self.client.get_or_create_collection(
                name=self.config.collection_name,
                embedding_function=self.embedding_fn,
            )

    def _load_embedding_model(self) -> tuple[SentenceTransformer, str]:
        local_dir = Path(self.config.embedding_model_dir)

        if local_dir.exists():
            self.logger.info("Loading local embedding model from: %s", local_dir)
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
            return SentenceTransformer(str(local_dir), local_files_only=True), str(local_dir)

        if not self.config.allow_online_download:
            raise FileNotFoundError(
                "Local embedding model not found and online download disabled. "
                f"Please place model files under: {local_dir} "
                "or set rag.allow_online_download=true once to download."
            )

        self.logger.info(
            "Local embedding model missing. Downloading once from HF: %s",
            self.config.embedding_model_id,
        )
        model = SentenceTransformer(self.config.embedding_model_id)
        local_dir.mkdir(parents=True, exist_ok=True)
        model.save(str(local_dir))
        self.logger.info("Saved embedding model locally to: %s", local_dir)
        return model, self.config.embedding_model_id

    def build_or_update(self) -> None:
        if not self.config.enabled:
            self.logger.info("RAG disabled")
            return

        docs = self._load_documents()
        if not docs:
            self.logger.warning("No RAG docs found in configured directories")
            return

        existing_ids = set(self.collection.get(include=[]).get("ids", []))
        ids: list[str] = []
        texts: list[str] = []
        metadatas: list[dict[str, str]] = []

        for source, text in docs:
            for idx, chunk in enumerate(self._chunk_text(text)):
                chunk_id = self._chunk_id(source, idx, chunk)
                if chunk_id in existing_ids:
                    continue
                ids.append(chunk_id)
                texts.append(chunk)
                metadatas.append({"source": source})

        if ids:
            self.collection.add(ids=ids, documents=texts, metadatas=metadatas)
            self.logger.info("Added %s chunks into RAG collection", len(ids))
        else:
            self.logger.info("RAG collection already up to date")

    def retrieve(self, query: str) -> list[str]:
        if not self.config.enabled or not query.strip():
            return []
        result = self.collection.query(query_texts=[query], n_results=int(self.config.top_k))
        docs = result.get("documents", [[]])[0]
        return [d for d in docs if d]

    def _load_documents(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []

        pdf_dir = Path(self.config.pdf_dir)
        if pdf_dir.exists():
            for path in pdf_dir.rglob("*.pdf"):
                text = self._read_pdf(path)
                if text.strip():
                    items.append((str(path), text))

        md_dir = Path(self.config.markdown_dir)
        if md_dir.exists():
            for ext in ("*.md", "*.markdown"):
                for path in md_dir.rglob(ext):
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    if text.strip():
                        items.append((str(path), text))

        self.logger.info("Loaded %s source documents for RAG", len(items))
        return items

    @staticmethod
    def _read_pdf(path: Path) -> str:
        reader = PdfReader(str(path))
        return "\n".join([(page.extract_text() or "") for page in reader.pages])

    def _chunk_text(self, text: str) -> list[str]:
        cleaned = "\n".join([line.strip() for line in text.splitlines() if line.strip()])
        chunk_size = int(self.config.chunk_size)
        overlap = int(self.config.chunk_overlap)
        if chunk_size <= 0:
            return [cleaned]

        chunks: list[str] = []
        start = 0
        while start < len(cleaned):
            end = min(len(cleaned), start + chunk_size)
            chunks.append(cleaned[start:end])
            if end == len(cleaned):
                break
            start = max(0, end - overlap)
        return chunks

    @staticmethod
    def _chunk_id(source: str, idx: int, chunk: str) -> str:
        digest = hashlib.sha1(f"{source}:{idx}:{chunk}".encode("utf-8")).hexdigest()  # noqa: S324
        return digest
