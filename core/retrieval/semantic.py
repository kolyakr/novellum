import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
import qdrant_client
from qdrant_client import models
from sentence_transformers import SentenceTransformer

class SemanticRetriever:
    """
    Manages dense vector search and point ingestion inside the Qdrant database,
    enforcing chronological gating (timeline_position <= lte).
    """
    def __init__(self, db_path: Union[str, Path], model_name: str = "BAAI/bge-large-zh-v1.5"):
        """
        Initializes the SemanticRetriever.

        Args:
            db_path: Path to the local Qdrant database folder or file.
            model_name: The SentenceTransformer model used for embedding generation.
        """
        self.client = qdrant_client.QdrantClient(path=str(db_path))
        self.model = SentenceTransformer(model_name)
        # Fetch embedding dimension from the model
        self.vector_dim = self.model.get_embedding_dimension()

    def generate_embedding(self, text: str) -> List[float]:
        """
        Generates normalized vector embeddings for the given text.
        """
        embeddings = self.model.encode(text, normalize_embeddings=True)
        return embeddings.tolist()

    def ensure_collection(self, collection_name: str) -> bool:
        """
        Ensures that the specified Qdrant collection exists. Creates it if missing.

        Returns:
            bool: True if created or already exists, False if error occurs.
        """
        try:
            self.client.get_collection(collection_name=collection_name)
            return True
        except Exception:
            # Collection is missing, create it
            self.client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_dim,
                    distance=models.Distance.COSINE
                )
            )
            return True

    def retrieve(self, query: str, collection_name: str, timeline_limit: Optional[float] = None, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Retrieves top similar points from Qdrant, filtered by timeline_position <= timeline_limit.

        Args:
            query: The search query string.
            collection_name: Qdrant collection name to search.
            timeline_limit: The maximum timeline position allowed to retrieve.
            limit: Number of results to return.

        Returns:
            List of dictionaries representing retrieved ScoredPoints.
        """
        query_vector = self.generate_embedding(query)
        
        query_filter = None
        if timeline_limit is not None:
            query_filter = models.Filter(
                must=[
                    models.FieldCondition(
                        key="timeline_position",
                        range=models.Range(
                            lte=timeline_limit
                        )
                    )
                ]
            )
            
        response = self.client.query_points(
            collection_name=collection_name,
            query=query_vector,
            query_filter=query_filter,
            limit=limit
        )

        return [
            {
                "id": str(point.id),
                "score": point.score,
                "payload": point.payload,
            }
            for point in response.points
        ]

    def ingest(self, payload: Dict[str, Any], collection_name: str, text_key: str = "text") -> Dict[str, Any]:
        """
        Embeds the text field from the payload and inserts/upserts the point to Qdrant.

        Args:
            payload: Dictionary containing metadata fields (timeline_position, text, etc.).
            collection_name: Qdrant collection to insert the point into.
            text_key: Payload dictionary key corresponding to the raw text to embed.

        Returns:
            Dict containing the generated point UUID and the insertion status.
        """
        if text_key not in payload:
            raise KeyError(f"Payload must contain text key '{text_key}' to calculate embeddings.")

        self.ensure_collection(collection_name)
        vector = self.generate_embedding(payload[text_key])
        point_id = str(uuid.uuid4())

        point = models.PointStruct(
            id=point_id,
            vector=vector,
            payload=payload
        )

        result = self.client.upsert(
            collection_name=collection_name,
            points=[point]
        )

        return {
            "id": point_id,
            "status": str(result.status)
        }
