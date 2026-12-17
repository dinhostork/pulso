"""Deprecated alias of `semantic.local_embeddings`; removed in v0.7.0.

The local embedding adapter moved to the shared `semantic` package (#86). This
module keeps the documented download command working for one release:

    uv run --locked --group embeddings python -m news.adapters.local_embeddings

Use `python -m semantic.local_embeddings` instead. New code must not import
this module.
"""

from semantic.local_embeddings import (
    DIMENSION,
    MODEL,
    REVISION,
    SOURCE_REPOSITORY,
    LocalEmbeddingProvider,
    download,
)

__all__ = [
    "DIMENSION",
    "MODEL",
    "REVISION",
    "SOURCE_REPOSITORY",
    "LocalEmbeddingProvider",
    "download",
]

if __name__ == "__main__":
    import runpy

    runpy.run_module("semantic.local_embeddings", run_name="__main__")
