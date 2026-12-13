"""Explicit one-time model download: python -m server.services.execution.prepare_embeddings."""
from .retrieval import MODEL, REVISION, get_worker_router, sync_router
from .roster import get_agent_roster


def main():
    from sentence_transformers import SentenceTransformer
    router = get_worker_router()
    cache = router.embedder.cache_dir
    SentenceTransformer(MODEL, revision=REVISION, cache_folder=str(cache), device='cpu', trust_remote_code=False)
    sync_router(get_agent_roster(),router)
    selection = router.select('setup check')
    if router.last_error:
        raise RuntimeError('Embedding warmup failed: '+router.last_error)
    print('Local embedding model ready. Worker embeddings are cached on first use.')


if __name__ == '__main__':
    main()
