import collections.abc

import pydantic


# Entity and Relation


class Entity(pydantic.BaseModel):
    name: str
    entity_type: str
    description: str | None = None
    metadata: dict[str, str] | None = pydantic.Field(
        default=None,
        description="Stored with the entity, merged into what an earlier upsert stored, and never returned by `/query`",
    )


class Relation(pydantic.BaseModel):
    source_entity: str = pydantic.Field(
        description="The `name` of the entity the relation starts from, in lowercase for `/query` and `/delete` to find it from that entity"
    )
    target_entity: str = pydantic.Field(
        description="The `name` of the entity the relation points to, in lowercase for `/query` and `/delete` to find it from that entity"
    )
    relation_type: str
    context: str | None = None


# Knowledge Metadata


class KnowledgeMetadata(pydantic.BaseModel):
    source: str | None = None
    source_id: str | None = None
    created_at: float | None = pydantic.Field(
        default=None,
        description="Unix time in seconds, the time of the upsert when omitted",
    )
    updated_at: float | None = pydantic.Field(
        default=None,
        description="Unix time in seconds, the time of the upsert when omitted",
    )


class KnowledgeChunkMetadata(KnowledgeMetadata):
    document_id: str | None = None


class KnowledgeMetadataFilter(pydantic.BaseModel):
    source: str | None = None
    source_id: str | None = None
    document_id: str | None = None
    entity_name: str | None = pydantic.Field(
        default=None,
        description="The `name` of an entity, matched after trimming and lowercasing",
    )

    @pydantic.model_validator(mode="after")
    def validate_at_least_one(self) -> "KnowledgeMetadataFilter":
        if all(
            v is None
            for v in [self.source, self.source_id, self.document_id, self.entity_name]
        ):
            raise ValueError("at least one filter field must be specified")
        return self


# Upsert


class UpsertRequest(pydantic.BaseModel):
    document_id: str = pydantic.Field(
        min_length=1,
        description="Identifies the document, whose chunks from an earlier upsert are replaced",
    )
    text: str = pydantic.Field(
        min_length=1,
        description="The document, split into chunks each ending at the last `.`, `．`, `。`, `?`, `？`, `!`, `！` or newline within `chunk_size` tokens, or at `chunk_size` tokens where there is none",
    )
    chunk_size: int | None = pydantic.Field(
        default=None,
        gt=0,
        description="The maximum number of `cl100k_base` tokens per chunk, the server's `DEFAULT_CHUNK_SIZE` when omitted, and at most the embedding model's input limit",
    )
    metadata: KnowledgeMetadata | None = None
    entities: collections.abc.Sequence[Entity] | None = pydantic.Field(
        default=None,
        description="Entities the text mentions, each merged into a stored one of the same `entity_type` with the same `name` ignoring case or a near-identical embedding, appending its `description`, and kept when the document is deleted",
    )
    relations: collections.abc.Sequence[Relation] | None = pydantic.Field(
        default=None,
        description="Relations between entities, each replacing a stored one with the same `source_entity`, `target_entity` and `relation_type`, and kept when the document is deleted",
    )


class UpsertResponse(pydantic.BaseModel):
    chunk_ids: collections.abc.Sequence[str] = pydantic.Field(
        description="The IDs of the stored chunks, `document_id` followed by `_` and the chunk's index from 0"
    )
    entity_ids: collections.abc.Sequence[str] = pydantic.Field(
        description="The IDs of the stored entities in the order of `entities`, that of the stored entity where one was merged"
    )
    relation_ids: collections.abc.Sequence[str]


# Query


class KnowledgeChunk(pydantic.BaseModel):
    id: str
    text: str = pydantic.Field(
        description="The chunk of the upserted `text`, with newlines replaced by spaces and surrounding whitespace stripped"
    )
    metadata: KnowledgeChunkMetadata


class KnowledgeChunkWithScore(KnowledgeChunk):
    score: float = pydantic.Field(
        description="1 minus the squared Euclidean distance between the embeddings of `query` and the chunk, 1 for an identical one"
    )


class EntityResult(pydantic.BaseModel):
    name: str
    entity_type: str
    description: str | None = None


class RelationResult(pydantic.BaseModel):
    source_entity: str
    target_entity: str
    relation_type: str
    context: str | None = None


class QueryRequest(pydantic.BaseModel):
    query: str = pydantic.Field(min_length=1)
    filter: KnowledgeMetadataFilter | None = pydantic.Field(
        default=None,
        description="Restricts `chunks` to those matching every one of `document_id`, `source` and `source_id` given exactly, while `entity_name` adds that entity to the ones `entities` and `relations` start from",
    )
    top_k: int | None = pydantic.Field(
        default=5, gt=0, le=100, description="The maximum number of `chunks`"
    )
    graph_depth: int | None = pydantic.Field(
        default=2,
        ge=0,
        le=5,
        description="`1` for only the relations touching the entities `query` or `entity_name` matches, any other value for those touching their neighbors too",
    )


class QueryResponse(pydantic.BaseModel):
    query: str
    chunks: collections.abc.Sequence[KnowledgeChunkWithScore] = pydantic.Field(
        description="The chunks closest to `query`, closest first"
    )
    entities: collections.abc.Sequence[EntityResult] = pydantic.Field(
        description="The entities one relation away from those `query` or `entity_name` matches, named in lowercase, or, where relations are stored but none touches a matched entity, the matched entities themselves named as upserted, and none while no relation is stored"
    )
    relations: collections.abc.Sequence[RelationResult] = pydantic.Field(
        description="The relations touching the entities `query` or `entity_name` matches, and with `graph_depth` other than 1 those touching their neighbors too"
    )


# Delete


class DeleteRequest(pydantic.BaseModel):
    filter: KnowledgeMetadataFilter = pydantic.Field(
        description="Deletes, for each field given, the chunks of that `document_id`, `source` or `source_id`, or the entity `entity_name` with its relations, leaving entities and relations otherwise in place"
    )


class DeleteResponse(pydantic.BaseModel):
    success: bool = pydantic.Field(
        description="Always `true`, as a failure returns an error status instead"
    )
