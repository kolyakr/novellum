from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from .semantic import SemanticRetriever
from .lexical import LexicalRetriever

class HybridRetriever:
    """
    Coordinates SemanticRetriever and LexicalRetriever to provide hybrid (dense + sparse)
    search. Fuses outputs via Reciprocal Rank Fusion (RRF) and refines the ranking
    using a local Cross-Encoder reranker model.
    """
    def __init__(
        self,
        db_path: Union[str, Path],
        vector_model_name: str = "BAAI/bge-large-zh-v1.5",
        reranker_model_name: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    ):
        """
        Initializes the HybridRetriever.

        Args:
            db_path: Path to the local Qdrant database.
            vector_model_name: Model name for semantic dense embeddings.
            reranker_model_name: Model name for cross-encoder reranking.
        """
        self.semantic = SemanticRetriever(db_path=db_path, model_name=vector_model_name)
        self.lexical = LexicalRetriever()
        self.reranker_model_name = reranker_model_name
        self.reranker = None

    def _ensure_reranker(self):
        """
        Lazily imports and initializes the Cross-Encoder model.
        """
        if self.reranker is None:
            from sentence_transformers import CrossEncoder
            self.reranker = CrossEncoder(self.reranker_model_name)

    def load_lexical_index(self, load_dir: Union[str, Path]):
        """
        Loads the lexical index from disk.
        """
        self.lexical.load(load_dir)

    def sync_lexical_index(self, collection_name: str):
        """
        Synchronizes the lexical index from Qdrant.
        """
        self.lexical.sync_from_vector_store(self.semantic, collection_name)

    @staticmethod
    def rerank_with_rrf(
        bm25_list: List[Dict[str, Any]],
        vector_list: List[Dict[str, Any]],
        k: int = 60
    ) -> List[Dict[str, Any]]:
        """
        Fuses two ranked lists using Reciprocal Rank Fusion (RRF).

        Args:
            bm25_list: List of lexical search results.
            vector_list: List of semantic search results.
            k: Parameter smoothing constant (default: 60).

        Returns:
            List of combined results sorted by their RRF score descending.
        """
        doc_map = {doc['id']: doc for doc in bm25_list}
        doc_map.update({doc['id']: doc for doc in vector_list})
        
        bm25_ranks = {doc['id']: i + 1 for i, doc in enumerate(bm25_list)}
        vector_ranks = {doc['id']: i + 1 for i, doc in enumerate(vector_list)}
        
        all_ids = set(bm25_ranks.keys()) | set(vector_ranks.keys())
        
        fused_results = []
        for doc_id in all_ids:
            rank_b = bm25_ranks.get(doc_id, 0)
            rank_v = vector_ranks.get(doc_id, 0)
            
            score = (1 / (k + rank_b) if rank_b > 0 else 0) + \
                    (1 / (k + rank_v) if rank_v > 0 else 0)
            
            doc_obj = doc_map[doc_id].copy()
            doc_obj['score'] = score
            fused_results.append(doc_obj)
        
        return sorted(fused_results, key=lambda x: x['score'], reverse=True)

    def retrieve(
        self,
        query: str,
        collection_name: str,
        timeline_limit: Optional[float] = None,
        limit: int = 5,
        pre_rerank_limit: int = 20,
        rrf_k: int = 60,
        rerank_top_k: int = 15
    ) -> List[Dict[str, Any]]:
        """
        Executes hybrid retrieval, fusions rankings, and reranks candidates.

        Args:
            query: The search query string.
            collection_name: Qdrant collection name to retrieve from.
            timeline_limit: Upper bound for narrative timeline_position.
            limit: The final number of relevant snippets to return.
            pre_rerank_limit: Number of candidates to retrieve from each retriever.
            rrf_k: Parameter smoothing constant for RRF.
            rerank_top_k: Number of fused candidates to input to the Cross-Encoder.

        Returns:
            List of reranked documents with cross_encoder_score.
        """
        # 1. Retrieve candidates from both systems
        semantic_results = self.semantic.retrieve(
            query=query,
            collection_name=collection_name,
            timeline_limit=timeline_limit,
            limit=pre_rerank_limit
        )

        lexical_results = self.lexical.retrieve(
            query=query,
            timeline_limit=timeline_limit,
            limit=pre_rerank_limit
        )

        # 2. Fuse rankings via RRF
        fused_results = self.rerank_with_rrf(lexical_results, semantic_results, k=rrf_k)
        if not fused_results:
            return []

        # 3. Slice top candidates for cross-encoder reranking
        candidates = fused_results[:rerank_top_k]

        # 4. Score candidates using the Cross-Encoder reranker
        self._ensure_reranker()
        pairs = [(query, doc["payload"].get("text", doc.get("text", ""))) for doc in candidates]
        scores = self.reranker.predict(pairs)

        for i, doc in enumerate(candidates):
            doc["cross_encoder_score"] = float(scores[i])

        # 5. Sort by Cross-Encoder score descending and return the top limit
        candidates.sort(key=lambda x: x["cross_encoder_score"], reverse=True)
        return candidates[:limit]
