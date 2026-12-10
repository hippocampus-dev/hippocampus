import collections.abc
import typing

import pydantic


class DocumentMetadata(pydantic.BaseModel):
    source: str | None = None
    source_id: str | None = None
    created_at: float | None = None
    updated_at: float | None = None


class DocumentChunkMetadata(DocumentMetadata):
    document_id: str | None = pydantic.Field(
        None, description="The `id` of the document the chunk was split from"
    )


class Range(pydantic.BaseModel):
    gte: float | None = None
    gt: float | None = None
    lte: float | None = None
    lt: float | None = None

    @pydantic.model_validator(mode="after")
    def validate_at_least_one(self) -> typing.Self:
        if all(v is None for v in [self.gte, self.gt, self.lte, self.lt]):
            raise ValueError("at least one range bound must be specified")
        return self


class DocumentMetadataFilter(pydantic.BaseModel):
    source: str | None = None
    source_any: collections.abc.Sequence[str] | None = pydantic.Field(
        None, description="Matches chunks whose `source` is any of these"
    )
    source_not: collections.abc.Sequence[str] | None = pydantic.Field(
        None, description="Matches chunks whose `source` is none of these"
    )
    source_id: str | None = None
    document_id: str | None = None
    created_at: Range | None = None
    updated_at: Range | None = None


# Upsert


class Document(pydantic.BaseModel):
    id: str = pydantic.Field(
        description="The prefix of the ids `{id}_0`, `{id}_1` and so on of the document's chunks, so upserting the same `id` again overwrites the chunks of the same index and keeps the rest"
    )
    text: str
    chunk_size: int | None = pydantic.Field(
        None,
        description="The maximum number of `cl100k_base` tokens in each chunk, the server's `DEFAULT_CHUNK_SIZE` when omitted, and at most the embedding model's input limit",
    )
    metadata: DocumentMetadata


class UpsertRequest(pydantic.BaseModel):
    documents: collections.abc.Sequence[Document]


class UpsertResponse(pydantic.BaseModel):
    ids: collections.abc.Sequence[str] = pydantic.Field(
        description="The `id` of each document upserted, once each in the order of first appearance"
    )


# Query


class DocumentChunk(pydantic.BaseModel):
    id: str = pydantic.Field(
        description="`{document_id}_{index}`, with `index` counting the document's chunks from 0"
    )
    text: str = pydantic.Field(
        description="The chunk of the document's `text`, with line breaks replaced by spaces and surrounding whitespace stripped"
    )
    metadata: DocumentChunkMetadata


class DocumentChunkWithScore(DocumentChunk):
    score: float = pydantic.Field(
        description="The reciprocal rank fusion of the chunk's ranks by embedding and by BM42 similarity, higher for a closer match"
    )


class Query(pydantic.BaseModel):
    query: str
    filter: DocumentMetadataFilter | None = pydantic.Field(
        None, description="Conditions every returned chunk satisfies all of"
    )
    top_k: int | None = pydantic.Field(
        3,
        description="The maximum number of chunks to return, taken from the 10 closest by embedding and the 10 closest by BM42",
    )


class QueryRequest(pydantic.BaseModel):
    queries: collections.abc.Sequence[Query]


class QueryResult(pydantic.BaseModel):
    query: str
    results: collections.abc.Sequence[DocumentChunkWithScore]


class QueryResponse(pydantic.BaseModel):
    results: collections.abc.Sequence[QueryResult]


# Delete


class DeleteRequest(pydantic.BaseModel):
    filter: DocumentMetadataFilter = pydantic.Field(
        description="Conditions every deleted chunk satisfies all of"
    )


class DeleteResponse(pydantic.BaseModel):
    success: bool
