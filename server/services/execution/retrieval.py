"""Bounded worker discovery: local semantic search, BM25, and dispatch context.

The JSON roster remains the source of worker identity. SQLite is only a local
metadata/embedding cache, not a vector database or a replacement for worker logs.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from html import escape
import logging
import math
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)
MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
# Model files are downloaded explicitly by the setup command, never on a chat turn.
REVISION = 'c9745ed1d9f207416be6d2e6f8de32d1f16199bf'
STOP = set('a an the to of for and or is it my me i in on at did do does please can you with from about that this have has what any'.split())


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[\w@.-]+", text.casefold()) if w not in STOP]


class LocalEmbedder:
    key = f'{MODEL}@{REVISION}:normalized-v1'

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self._model = None

    def encode(self, texts: list[str]):
        if self._model is None:
            snapshot = self.cache_dir / ('models--' + MODEL.replace('/', '--')) / 'snapshots' / REVISION
            if not snapshot.is_dir():
                raise FileNotFoundError('Run python -m server.services.execution.prepare_embeddings first')
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(
                str(snapshot), local_files_only=True, device='cpu', trust_remote_code=False,
            )
        return self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)


@dataclass(frozen=True)
class Worker:
    name: str
    description: str
    last_used: int


@dataclass
class Selection:
    workers: list[Worker]
    total: int
    semantic_available: bool
    mode: str

    def render(self, max_chars: int = 5000) -> str:
        # Bound the actual escaped representation, including pathological names.
        header = (f'<worker_selection total="{self.total}" mode="{self.mode}" '
                  f'semantic_available="{str(self.semantic_available).lower()}" />\n')
        lines = [header.rstrip()]
        size = len(header)
        for w in self.workers:
            line = f'<agent name="{escape(w.name, quote=True)}" purpose="{escape(w.description[:400], quote=True)}" />'
            if size + len(line) + 1 > max_chars:
                continue
            lines.append(line)
            size += len(line) + 1
        return '\n'.join(lines)


class WorkerRouter:
    def __init__(self, path: Path, embedder=None, mode: str = 'hybrid', top_k: int = 8, recent_slots: int = 2):
        self.path = path
        self.embedder = embedder if embedder is not None else LocalEmbedder(path.parent / 'embedding_model')
        self.mode = mode
        self.top_k = max(1, min(top_k, 20))
        self.recent_slots = max(0, min(recent_slots, self.top_k // 2))
        self._lock = threading.RLock()
        self._query_cache = OrderedDict()
        self._retry_after = 0.0
        self.last_error = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS workers (name TEXT PRIMARY KEY, description TEXT NOT NULL, last_used INTEGER NOT NULL DEFAULT 0)')
            db.execute('CREATE TABLE IF NOT EXISTS embeddings (name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, vector BLOB NOT NULL)')

    def _db(self):
        return sqlite3.connect(self.path, timeout=30)

    def sync(self, names: list[str], describe: Callable[[str], str] = lambda name: ''):
        """Migrate names-only rosters lazily; inspect each old log at most once."""
        with self._lock, self._db() as db:
            existing = {r[0] for r in db.execute('SELECT name FROM workers')}
            current = set(names)
            for name in current - existing:
                db.execute('INSERT INTO workers(name,description) VALUES (?,?)', (name, describe(name)[:400]))
            for name in existing - current:
                db.execute('DELETE FROM workers WHERE name=?', (name,))
                db.execute('DELETE FROM embeddings WHERE name=?', (name,))

    def record_dispatch(self, name: str, instructions: str):
        with self._lock, self._db() as db:
            db.execute('INSERT INTO workers(name,description,last_used) VALUES (?,?,?) '
                       'ON CONFLICT(name) DO UPDATE SET last_used=excluded.last_used, '
                       "description=CASE WHEN workers.description='' THEN excluded.description ELSE workers.description END",
                       (name, instructions[:400], time.time_ns()))

    def clear(self):
        with self._lock, self._db() as db:
            db.execute('DELETE FROM workers')
            db.execute('DELETE FROM embeddings')
            self._query_cache.clear()
            self._retry_after = 0.0
            self.last_error = None

    def _vectors(self, records: list[Worker], query: str):
        import numpy as np
        key = self.embedder.key
        texts = [w.name + '\n' + w.description for w in records]
        fingerprints = [sha256((key + '\n' + text).encode()).hexdigest() for text in texts]
        with self._db() as db:
            cached = {name: (fp, raw) for name, fp, raw in db.execute('SELECT name,fingerprint,vector FROM embeddings')}
            missing = [i for i,w in enumerate(records) if w.name not in cached or cached[w.name][0] != fingerprints[i]]
            if missing:
                vectors = self.embedder.encode([texts[i] for i in missing])
                for i, vector in zip(missing, vectors):
                    raw = np.asarray(vector, dtype=np.float32).tobytes()
                    db.execute('INSERT OR REPLACE INTO embeddings VALUES (?,?,?)', (records[i].name, fingerprints[i], raw))
                    cached[records[i].name] = (fingerprints[i], raw)
            matrix = np.vstack([np.frombuffer(cached[w.name][1], dtype=np.float32) for w in records])
        cache_key = (key, query)
        if cache_key not in self._query_cache:
            self._query_cache[cache_key] = np.asarray(self.embedder.encode([query])[0], dtype=np.float32)
            if len(self._query_cache) > 64:
                self._query_cache.popitem(last=False)
        q = self._query_cache[cache_key]
        scores = matrix @ q
        if not np.isfinite(scores).all():
            raise ValueError('Non-finite embedding similarity')
        return scores.tolist()

    def select(self, query: str, transcript: str = '', message_type: str = 'user', limit: int | None = None, include_recent: bool = True) -> Selection:
        with self._lock:
            with self._db() as db:
                records = [Worker(*r) for r in db.execute('SELECT name,description,last_used FROM workers ORDER BY name')]
            k = min(limit or self.top_k, self.top_k)
            if not records:
                return Selection([], 0, False, self.mode)
            # Resolve short follow-ups from a bounded recent conversation tail.
            ambiguous = len(words(query)) <= 3 or bool(re.search(r'\b(it|that|those|them|same)\b', query.casefold()))
            search_text = query[:1000]
            if ambiguous and transcript:
                search_text += '\nRecent conversation:\n' + transcript[-1800:]
            docs = [words(w.name + ' ' + w.name + ' ' + w.description) for w in records]
            terms = set(words(search_text))
            lengths = [len(d) for d in docs]
            avg = sum(lengths)/max(len(lengths),1) or 1
            df = Counter(t for d in docs for t in set(d))
            lexical = []
            for d in docs:
                counts = Counter(d)
                score = 0.0
                for t in terms & counts.keys():
                    f = counts[t]
                    idf = math.log(1 + (len(docs)-df[t]+0.5)/(df[t]+0.5))
                    score += idf*f*2.2/(f+1.2*(0.25+0.75*len(d)/avg))
                lexical.append(score)
            semantic = [0.0]*len(records)
            available = False
            if self.mode not in {'keyword','recent'} and time.monotonic() >= self._retry_after:
                try:
                    semantic = self._vectors(records, search_text)
                    available = True
                    self.last_error = None
                    self._retry_after = 0.0
                except Exception as exc:
                    self.last_error = type(exc).__name__
                    self._retry_after = time.monotonic() + 60
                    log.warning('Worker embeddings unavailable; using keyword/context retrieval (%s)', self.last_error)
            # Reciprocal rank fusion combines rankings, not incompatible raw scores.
            fused = [0.0]*len(records)
            channels = []
            if self.mode not in {'vector', 'recent'}:
                channels.append(lexical)
            if available:
                channels.append(semantic)
            for scores in channels:
                order = sorted(range(len(records)), key=lambda i: (-scores[i],records[i].name))
                for rank,i in enumerate(order, 1):
                    if scores[i] > 0:
                        fused[i] += 1/(60+rank)
            # Exact full names and the source worker of an internal completion are protected.
            explicit = [i for i,w in enumerate(records) if w.name.casefold() in query.casefold()]
            source = []
            if message_type == 'agent':
                source = [i for i,w in enumerate(records) if re.search(r'\[(?:SUCCESS|FAILED)\] '+re.escape(w.name)+r':', query)]
            recent = sorted([i for i,w in enumerate(records) if w.last_used], key=lambda i: -records[i].last_used)
            protected = list(dict.fromkeys(source + explicit))
            if self.mode == 'hybrid' and include_recent:
                protected += [i for i in recent[:self.recent_slots] if i not in protected]
            order = sorted(range(len(records)), key=lambda i: (-fused[i],records[i].name))
            if self.mode == 'recent':
                order = recent + order
            selected = list(dict.fromkeys(protected + order))[:k]
            return Selection([records[i] for i in selected],len(records),available,self.mode)


@lru_cache(maxsize=1)
def get_worker_router() -> WorkerRouter:
    from ...config import get_settings
    s = get_settings()
    return WorkerRouter(Path(__file__).resolve().parents[2] / 'data' / 'worker_retrieval.sqlite',
                        top_k=s.worker_shortlist_size, recent_slots=s.worker_recent_slots)


def sync_router(roster, router: WorkerRouter):
    from .log_store import get_execution_agent_logs
    logs = get_execution_agent_logs()
    def describe(name):
        for tag, _, payload in logs.iter_entries(name):
            if tag == 'agent_request':
                return payload[:400]
        return ''
    roster.load()
    router.sync(roster.get_agents(), describe)
