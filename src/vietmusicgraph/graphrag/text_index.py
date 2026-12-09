"""BM25, optional multilingual E5 embeddings, and rank fusion over verified corpus chunks."""

from collections import Counter, defaultdict
import hashlib
from io import BytesIO
import json
from math import log
from pathlib import Path
import re
import tempfile

from vietmusicgraph.core.io import file_lock, sha256
from vietmusicgraph.evaluation.corpus_quality import verify_corpus
from vietmusicgraph.preprocessing.normalize import match_key

TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
E5_ID = "intfloat/multilingual-e5-small"
E5_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def tokenize(value: str) -> list[str]:
    return TOKEN.findall(match_key(value))


def _jsonl(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


class TextIndex:
    def __init__(self, chunks: list[dict]):
        self.chunks = tuple(chunks)
        self.postings = defaultdict(list)
        self.lengths = []
        for i, chunk in enumerate(self.chunks):
            words = tokenize(chunk["text"])
            self.lengths.append(len(words))
            for token, frequency in Counter(words).items():
                self.postings[token].append((i, frequency))
        self.mean_length = sum(self.lengths) / max(1, len(self.lengths)) or 1

    @classmethod
    def from_path(cls, corpus: Path):
        corpus = Path(corpus)
        verify_corpus(corpus)
        documents = {row["document_id"]: row for row in _jsonl(corpus / "documents.jsonl")}
        chunks = []
        for row in _jsonl(corpus / "chunks.jsonl"):
            doc = documents[row["document_id"]]
            if not str(doc.get("source_rights", "")).startswith("CC"):
                continue
            chunks.append(
                {
                    **row,
                    "title": doc["title"],
                    "attribution_url": doc.get("attribution_url"),
                    "revision_url": doc.get("revision_url") or row["source_url"],
                    "source_rights": doc["source_rights"],
                }
            )
        return cls(chunks)

    def _rank(self, scores: dict[int, float], limit: int) -> list[dict]:
        ranked = sorted(scores, key=lambda i: (-scores[i], self.chunks[i]["chunk_id"]))
        return [{**self.chunks[i], "score": float(scores[i])} for i in ranked[: max(0, min(limit, 30))]]

    def query(self, query: str, *, limit: int = 5) -> list[dict]:
        scores = defaultdict(float)
        n = len(self.chunks)
        for token in set(tokenize(query)):
            terms = self.postings.get(token, ())
            idf = log(1 + (n - len(terms) + 0.5) / (len(terms) + 0.5))
            for i, frequency in terms:
                norm = 1.2 * (0.25 + 0.75 * self.lengths[i] / self.mean_length)
                scores[i] += idf * frequency * 2.2 / (frequency + norm)
        return self._rank(scores, limit)


class E5Embedder:
    """CPU ONNX inference using official E5 tokenizer, masked pooling and L2 normalization."""

    def __init__(self, model_directory: Path, *, threads: int = 2):
        import onnxruntime
        from tokenizers import Tokenizer

        model_directory = Path(model_directory)
        model = model_directory / "model_qint8_avx512_vnni.onnx"
        tokenizer_path = model_directory / "tokenizer.json"
        self.model_digest = sha256(model)
        self.tokenizer_digest = sha256(tokenizer_path)
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("<pad>"), pad_token="<pad>")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = max(1, min(threads, 8))
        options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_names = {row.name for row in self.session.get_inputs()}

    def encode(self, texts: list[str], *, prefix: str):
        import numpy as np

        encoded = self.tokenizer.encode_batch([prefix + item for item in texts])
        attention = np.array([row.attention_mask for row in encoded], dtype=np.int64)
        available = {
            "input_ids": np.array([row.ids for row in encoded], dtype=np.int64),
            "attention_mask": attention,
            "token_type_ids": np.array([row.type_ids for row in encoded], dtype=np.int64),
        }
        outputs = self.session.run(None, {key: available[key] for key in self.input_names})
        hidden = outputs[0]
        if hidden.ndim == 3:
            hidden = (hidden * attention[..., None]).sum(axis=1) / attention.sum(axis=1, keepdims=True)
        if hidden.ndim != 2:
            raise ValueError("Unexpected E5 output shape")
        norms = np.linalg.norm(hidden, axis=1, keepdims=True)
        vectors = (hidden / np.maximum(norms, 1e-12)).astype(np.float32)
        if not np.isfinite(vectors).all():
            raise ValueError("E5 returned a non-finite vector")
        return vectors


class DenseTextIndex:
    """Persist passage vectors only, keyed to verified corpus and model files."""

    def __init__(
        self, index: TextIndex, embedder: E5Embedder, cache_directory: Path, *, batch_size: int = 12
    ):
        import numpy as np

        self.index = index
        self.embedder = embedder
        self.cache_directory = Path(cache_directory)
        self.cache_directory.mkdir(parents=True, exist_ok=True)
        identity = {
            "model_id": E5_ID,
            "revision": E5_REVISION,
            "model_sha256": embedder.model_digest,
            "tokenizer_sha256": embedder.tokenizer_digest,
            "pooling": "masked_mean_l2",
            "chunk_hashes": [
                (row["chunk_id"], hashlib.sha256(row["text"].encode("utf-8")).hexdigest())
                for row in index.chunks
            ],
        }
        key = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.cache_key = key
        cache = self.cache_directory / f"{key}.npz"
        with file_lock(cache.with_suffix(".lock")):
            if cache.exists():
                with np.load(cache, allow_pickle=False) as stored:
                    self.vectors = stored["vectors"]
            else:
                batch_size = max(1, min(batch_size, 32))
                batches = []
                for start in range(0, len(index.chunks), batch_size):
                    fragment = index.chunks[start : start + batch_size]
                    partial = self.cache_directory / f"{key}.{start:06}.npy"
                    if partial.exists():
                        batch = np.load(partial, allow_pickle=False)
                    else:
                        batch = embedder.encode([row["text"] for row in fragment], prefix="passage: ")
                        self._write_array(partial, batch)
                    batches.append(batch)
                self.vectors = np.concatenate(batches) if batches else np.empty((0, 384), dtype=np.float32)
                self._write_array(cache, self.vectors, archive=True)
            if (
                self.vectors.ndim != 2
                or len(self.vectors) != len(index.chunks)
                or not np.isfinite(self.vectors).all()
            ):
                raise ValueError("Dense cache does not match the corpus")

    @staticmethod
    def _write_array(path, vectors, *, archive=False):
        import numpy as np

        buffer = BytesIO()
        if archive:
            np.savez_compressed(buffer, vectors=vectors)
        else:
            np.save(buffer, vectors, allow_pickle=False)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(buffer.getbuffer())
                stream.close()
                temporary.replace(path)
            finally:
                if not stream.closed:
                    stream.close()
                temporary.unlink(missing_ok=True)

    def query(self, query: str, *, limit: int = 5) -> list[dict]:
        if not len(self.vectors):
            return []
        query_vector = self.embedder.encode([query], prefix="query: ")[0]
        values = self.vectors @ query_vector
        return self.index._rank(dict(enumerate(values)), limit)


def fuse_rankings(rankings, *, limit: int = 5, k: int = 60) -> list[dict]:
    scores = defaultdict(float)
    records = {}
    for ranking in rankings:
        for position, row in enumerate(ranking, start=1):
            identifier = row["chunk_id"]
            records[identifier] = row
            scores[identifier] += 1 / (k + position)
    return [
        {**records[key], "score": scores[key]}
        for key in sorted(records, key=lambda value: (-scores[value], value))[:limit]
    ]
