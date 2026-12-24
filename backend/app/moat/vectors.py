"""Tiny pure-Python vector helpers, so the taste model needs no numpy at import time."""
import math


def to_list(embedding) -> list[float] | None:
    """pgvector may hand back a numpy array, a list or a "[...]" string."""
    if embedding is None:
        return None
    if isinstance(embedding, str):
        text = embedding.strip().strip("[]")
        return [float(value) for value in text.split(",")] if text else None
    return [float(value) for value in embedding]


def norm(vector: list[float]) -> float:
    return math.sqrt(sum(value * value for value in vector))


def normalize(vector: list[float]) -> list[float] | None:
    length = norm(vector)
    if length < 1e-9:
        return None
    return [value / length for value in vector]


def weighted_mean(vectors: list[tuple[list[float], float]]) -> list[float] | None:
    total = sum(weight for _, weight in vectors)
    if not vectors or total <= 0:
        return None
    size = len(vectors[0][0])
    mean = [0.0] * size
    for vector, weight in vectors:
        for index in range(size):
            mean[index] += vector[index] * weight
    return [value / total for value in mean]


def subtract(a: list[float], b: list[float]) -> list[float]:
    return [x - y for x, y in zip(a, b)]


def cosine(a: list[float], b: list[float]) -> float:
    na, nb = norm(a), norm(b)
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)
