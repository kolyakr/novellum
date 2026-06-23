import bm25s
import Stemmer
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from .semantic import SemanticRetriever

class LexicalRetriever:
    """
    Manages keyword-based search using the bm25s lexical matching engine,
    supporting temporal filtering (timeline_position <= timeline_limit)
    by either querying a pre-built global index with post-retrieval filtering,
    or dynamically indexing chronological subsets.
    """
    def __init__(self, language: str = "english"):
        """
        Initializes the LexicalRetriever.

        Args:
            language: The language for PyStemmer tokenization (default: english).
        """
        self.stemmer = Stemmer.Stemmer(language)
        self.corpus: List[Dict[str, Any]] = []
        self.retriever: Optional[bm25s.BM25] = None

    def load_corpus(self, docs: List[Dict[str, Any]]):
        """
        Loads a document corpus directly from a list of dictionaries.

        Args:
            docs: List of dicts, each must contain 'text' and 'timeline_position'.
        """
        self.corpus = docs
        self.retriever = None  # Reset index as corpus has changed

    def sync_from_vector_store(self, semantic_retriever: SemanticRetriever, collection_name: str):
        """
        Scrolls all points from the Qdrant database to populate the local corpus.

        Args:
            semantic_retriever: An instance of SemanticRetriever.
            collection_name: Qdrant collection name to load.
        """
        all_points = []
        next_offset = None

        while True:
            points, next_offset = semantic_retriever.client.scroll(
                collection_name=collection_name,
                limit=100,
                with_vectors=False,
                with_payload=True,
                offset=next_offset
            )
            all_points.extend(points)
            if next_offset is None:
                break

        self.corpus = []
        for point in all_points:
            payload = point.payload
            if payload and "text" in payload and "timeline_position" in payload:
                self.corpus.append({
                    "id": str(point.id),
                    "text": payload["text"],
                    "timeline_position": payload["timeline_position"],
                    "payload": payload
                })
        self.retriever = None  # Reset index as corpus has changed

    def index(self):
        """
        Builds the BM25 index on the entire loaded corpus.
        """
        if not self.corpus:
            raise ValueError("Corpus is empty. Load a corpus before indexing.")
        corpus_texts = [doc["text"] for doc in self.corpus]
        corpus_tokens = bm25s.tokenize(corpus_texts, stopwords="en", stemmer=self.stemmer)
        self.retriever = bm25s.BM25(corpus=self.corpus)
        self.retriever.index(corpus_tokens)

    def save(self, save_dir: Union[str, Path]):
        """
        Saves the BM25 index and its corpus to disk.
        """
        if self.retriever is None:
            if self.corpus:
                self.index()
            else:
                raise ValueError("No index built and corpus is empty. Cannot save.")
        
        save_path = Path(save_dir)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        self.retriever.save(str(save_path))

    def load(self, load_dir: Union[str, Path]):
        """
        Loads the BM25 index and its corpus from disk.
        """
        self.retriever = bm25s.BM25.load(str(load_dir), load_corpus=True)
        self.corpus = self.retriever.corpus

    def retrieve(self, query: str, timeline_limit: Optional[float] = None, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Performs chronologically gated keyword search over the corpus.

        If a pre-built index is loaded/indexed (self.retriever is not None),
        queries it and filters the results post-retrieval by timeline_limit.
        Otherwise, builds a dynamic index on the fly on the filtered corpus subset.

        Args:
            query: The search query string.
            timeline_limit: The maximum timeline position allowed to retrieve.
            limit: The number of top results to return.

        Returns:
            List of dictionaries representing retrieved documents matching the query.
        """
        if self.retriever is not None:
            if not self.corpus:
                return []
            
            query_tokens = bm25s.tokenize(query, stemmer=self.stemmer)
            k = len(self.corpus)
            results, scores = self.retriever.retrieve(query_tokens, k=k)
            
            retrieved_results = []
            for i in range(results.shape[1]):
                doc = results[0, i]
                score = scores[0, i]
                
                if timeline_limit is None or doc.get("timeline_position", 0.0) <= timeline_limit:
                    retrieved_results.append({
                        "id": doc.get("id"),
                        "score": float(score),
                        "payload": doc.get("payload", doc)
                    })
                    if len(retrieved_results) >= limit:
                        break
            return retrieved_results

        # Fallback to dynamic subset indexing
        # Filter docs prior to the timeline limit
        filtered_docs = [
            doc for doc in self.corpus
            if timeline_limit is None or doc.get("timeline_position", 0.0) <= timeline_limit
        ]

        if not filtered_docs:
            return []

        # Tokenize the filtered corpus
        corpus_texts = [doc["text"] for doc in filtered_docs]
        corpus_tokens = bm25s.tokenize(corpus_texts, stopwords="en", stemmer=self.stemmer)

        # Build dynamic BM25 index on the subset
        retriever = bm25s.BM25()
        retriever.index(corpus_tokens)

        # Tokenize search query
        query_tokens = bm25s.tokenize(query, stemmer=self.stemmer)

        # Retrieve matches
        k = min(limit, len(filtered_docs))
        results, scores = retriever.retrieve(query_tokens, k=k)

        retrieved_results = []
        for i in range(results.shape[1]):
            idx = results[0, i]
            score = scores[0, i]
            doc = filtered_docs[idx]

            retrieved_results.append({
                "id": doc.get("id"),
                "score": float(score),
                "payload": doc.get("payload", doc)
            })

        return retrieved_results
