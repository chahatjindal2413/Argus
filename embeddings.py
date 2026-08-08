"""Turn text into vectors (embeddings) so we can search errors by MEANING.

Uses a small LOCAL model (model2vec) -- no API key, runs on your machine.
The first run downloads a ~30MB model once. If that model can't be fetched,
it falls back to a simple local vector so nothing crashes (semantic quality is
lower in that mode, but the app still works).
"""
import hashlib
import numpy as np

MODEL_NAME = "minishlab/potion-base-8M"
DIM = 256

_model = None
_use_model = None   # None = not tried yet, True/False after


def _load():
    global _model, _use_model
    if _use_model is not None:
        return
    try:
        from model2vec import StaticModel
        _model = StaticModel.from_pretrained(MODEL_NAME)
        _use_model = True
        print("[embeddings] using local neural model:", MODEL_NAME)
    except Exception as e:
        _use_model = False
        print("[embeddings] model unavailable, using fallback embedding:", repr(e))


def _fallback(text):
    """Deterministic char-trigram hashing vector. Only used if the model can't load."""
    v = np.zeros(DIM, dtype=np.float32)
    t = (text or "").lower()
    for i in range(max(len(t) - 2, 0)):
        h = int(hashlib.md5(t[i:i + 3].encode()).hexdigest(), 16) % DIM
        v[h] += 1.0
    n = np.linalg.norm(v)
    return v / n if n else v


def embed(text):
    _load()
    if _use_model:
        return np.asarray(_model.encode([text])[0], dtype=np.float32)
    return _fallback(text)


def embed_str(text):
    """Format as a pgvector literal, e.g. '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.6f}" for x in embed(text)) + "]"
