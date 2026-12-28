import collections.abc

import pydantic


class MemoryMetadata(pydantic.BaseModel):
    memory_id: str = pydantic.Field(
        description="Identifier of the memory kept for `category`, shared by all of its chunks and derived from the category name"
    )
    category: str
    source: str | None = None
    source_id: str | None = None


class MemoryMetadataFilter(pydantic.BaseModel):
    memory_id: str | None = None
    category: str | None = None
    source: str | None = None
    source_id: str | None = None


# Upsert


class Document(pydantic.BaseModel):
    text: str = pydantic.Field(
        description="Content to remember, in which account numbers and secrets are first replaced by `[REDACTED:ACCOUNT_NUMBER]` and `[REDACTED:SECRET]` where the server has `PRIVACY_FILTER_BASE_URL`"
    )
    chunk_size: int | None = pydantic.Field(
        None,
        description="Maximum `cl100k_base` tokens per chunk each merged memory is stored in, capped at the embedding model's limit, taken from the first document for the whole request, or the server's `DEFAULT_CHUNK_SIZE` when null",
    )


class UpsertRequest(pydantic.BaseModel):
    documents: collections.abc.Sequence[Document]
    categories: collections.abc.Sequence[str] = pydantic.Field(
        description="Categories an LLM sorts the documents' content into, each kept as one memory that new content is merged into, dropping content that fits none and putting a document with nothing that fits, or whose sorting fails, wholly into the first"
    )


class UpsertResponse(pydantic.BaseModel):
    ids: collections.abc.Sequence[str] = pydantic.Field(
        description="The `memory_id` of each of `categories`, in the same order"
    )


# Query


class Memory(pydantic.BaseModel):
    id: str
    text: str
    metadata: MemoryMetadata


class MemoryChunk(pydantic.BaseModel):
    id: str = pydantic.Field(
        description="`memory_id` followed by `_` and the chunk's position in the memory, or `memory_id` alone for the whole memory returned for an empty `query`"
    )
    text: str
    metadata: MemoryMetadata


class MemoryChunkWithScore(MemoryChunk):
    score: float = pydantic.Field(
        description="Reciprocal rank fusion score of the OpenAI embedding and BM42 searches, or 1.0 for the whole memory returned for an empty `query`"
    )


class Query(pydantic.BaseModel):
    query: str = pydantic.Field(
        description="Text to search for, or empty to get the whole memory of `filter.category` as one chunk"
    )
    filter: MemoryMetadataFilter | None = pydantic.Field(
        None,
        description="Metadata the returned chunks must match exactly in every non-null field, of which only `category` applies, and is required, when `query` is empty",
    )
    top_k: int | None = pydantic.Field(
        3,
        description="Maximum number of chunks to return for a non-empty `query`, taken from the 10 closest by embedding and the 10 closest by BM42",
    )


class QueryRequest(pydantic.BaseModel):
    queries: collections.abc.Sequence[Query]


class QueryResult(pydantic.BaseModel):
    query: str
    results: collections.abc.Sequence[MemoryChunkWithScore]


class QueryResponse(pydantic.BaseModel):
    results: collections.abc.Sequence[QueryResult] = pydantic.Field(
        description="One result per query, with those for an empty `query` first"
    )


# Delete


class DeleteRequest(pydantic.BaseModel):
    filter: MemoryMetadataFilter = pydantic.Field(
        description="Metadata the deleted chunks must match exactly in every non-null field"
    )


class DeleteResponse(pydantic.BaseModel):
    success: bool = pydantic.Field(
        description="Whether Qdrant reports the deletion as completed"
    )
