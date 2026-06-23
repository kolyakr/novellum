# Novellum: Local-First Agentic Narrative Generation & Memory Engine

Novellum is an advanced, local-first narrative generation system that coordinates a stateful multi-agent network (via **LangGraph**) to write complex stories. It bridges creative AI writing (cloud APIs) with a reliable memory/truth layer (local databases & files) while enforcing strict chronological safety and world-state consistency.

---

## Project Architecture & Concepts

Unlike monolithic LLM writers, Novellum separates creative generation from memory:
1. **Creative Layer**: Generates prose and outlines using advanced cloud LLM APIs (e.g. Anthropic, Groq, OpenAI).
2. **Memory & State Layer**: Stores narrative history, character dossiers, location descriptions, and items in local storage:
   - **Vector Database (Qdrant)**: Stores chunked narrative prose for dense semantic search.
   - **Lexical Search (BM25s)**: Tracks keyword matches for factual lore verification.
   - **Obsidian Vault**: Stores human-readable, AI-synchronized entities (characters, items, locations) in Markdown format with structured YAML metadata and chronology event lists.
3. **Verification Loop**: LangGraph agents reconcile narrative drafts against the world state, raising contradictions to a Critic Agent if characters try to teleport, use items they do not own, or violate past events.

```mermaid
graph TD
    User([Writer Input]) -->|Prompt & Chapter Bookmark| Backend[FastAPI Backend]
    Backend -->|Initialize AgentState| Retriever[Retriever Agent]
    
    subgraph Memory Retrieval
        Retriever <-->|Temporal Vector Search| VectorDB[(Qdrant Vector DB)]
        Retriever <-->|Keyword & Chronology Match| Wiki[(Agentic Wiki Vault)]
    end

    Retriever -->|Inject Lore & History Context| Writer[Writer Agent]
    Writer -->|Generate Narrative Draft| Extractor[Llama State Extractor]
    
    subgraph Extraction & Check
        Extractor -->|JSON World-State Diff| Consistency[Consistency Agent]
        Consistency -->|Check In-Memory Constraints| Wiki
    end
    
    Consistency -->|No Conflicts| WikiSync[Wiki Sync Agent]
    Consistency -->|Lore Conflicts Found| Critic[Critic Agent]
    
    Critic -->|Refined Writing Instructions| Writer
    
    subgraph Synchronized Out
        WikiSync -->|Markdown YAML & Chronology Sync| Wiki
        WikiSync -->|Commit Text Passage| VectorDB
        WikiSync -->|Return Verified Scene| User
    end
```

---

## What Has Been Done So Far

### 1. Hybrid Chrono-Gated Retrieval Engine (`core/retrieval/`)
A fully-featured hybrid retriever has been designed and implemented in the codebase:
* **Semantic Retriever ([semantic.py](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/core/retrieval/semantic.py))**: Manages dense vector search using a local `SentenceTransformer` embedding model (`BAAI/bge-large-zh-v1.5`) and a local Qdrant database. Implements **chronological gating** via a metadata range filter (`timeline_position <= T_current`) to prevent temporal leaks (spoilers from future chapters).
* **Lexical Retriever ([lexical.py](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/core/retrieval/lexical.py))**: Implements sparse keyword matching using `bm25s` and PyStemmer. Supports two temporal modes:
  1. *Pre-built Index Mode*: Queries a global index and filters results post-retrieval.
  2. *Dynamic Index Mode*: Builds a temporary index on-the-fly from a chronologically-filtered corpus subset.
* **Hybrid Fusion ([fusion.py](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/core/retrieval/fusion.py))**: Combines semantic and lexical retrieval candidates using **Reciprocal Rank Fusion (RRF)**, then reranks candidates using a Cross-Encoder model (`cross-encoder/ms-marco-MiniLM-L6-v2`) to supply the top 3–5 most relevant snippets to the writing agent.

### 2. Prototyping & Pipeline Design (`notebooks/`)
Isolated prototyping stages have been implemented inside 7 Jupyter Notebooks:
* **[creating_agentic_wiki.ipynb](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/notebooks/creating_agentic_wiki.ipynb)**: Reconstructs a local Obsidian-style markdown directory structure (`data/frankenstein-wiki/`) by parsing logs. Automatically generates character sheets, locations, items, YAML frontmatter attributes, and chronology logs.
* **[semantic_retrieval.ipynb](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/notebooks/semantic_retrieval.ipynb)**: Prototypes dense vector search, collection creation, and chronological filtering in Qdrant.
* **[lexical_word_match.ipynb](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/notebooks/lexical_word_match.ipynb)**: Implements and benchmarks keyword search using `bm25s` with stemmer support and temporal gating.
* **[reranker.ipynb](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/notebooks/reranker.ipynb)**: Combines dense and lexical lists through RRF and performs Cross-Encoder reranking experiments.
* **[pre_writing_stage.ipynb](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/notebooks/pre_writing_stage.ipynb)**: Implements the **Lore Researcher Agent** loop in LangGraph. Configures tool definitions (`read_wiki_sheet`, `retrieve_hybrid_context`, `list_wiki_sheets`) and thinking-first LLM reasoning to produce structured scene briefs.
* **[rag_benchmark_creation.ipynb](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/notebooks/rag_benchmark_creation.ipynb)**: Automates the chunking of the *Frankenstein* novel, queries Groq API models to produce question-answer evaluation tuples, and creates annotated datasets.
* **[agentic_wiki_benchmark.ipynb](file:///Users/nickol/My%20Fucking%20Stuff/machine%20learning/code/novellum/notebooks/agentic_wiki_benchmark.ipynb)**: Evaluates state extractor models (e.g. Llama-3.3-70B on Groq) on parsing narratives into structured JSON updates while enforcing alias resolution rules.

---

## Codebase File Map

```
/
├── core/
│   └── retrieval/              # Production hybrid retrieval code
│       ├── __init__.py
│       ├── semantic.py         # Qdrant dense vector index wrapper
│       ├── lexical.py          # BM25s keyword index wrapper
│       └── fusion.py           # Reciprocal Rank Fusion & Cross-Encoder reranker
├── data/
│   ├── frankenstein-wiki/      # Local Obsidian Vault (generated)
│   │   ├── characters/
│   │   ├── locations/
│   │   └── items/
│   ├── Frankenstein.pdf        # Raw story asset
│   └── *.jsonl                 # Log files and evaluation datasets
├── db/                         # Local database folder
│   ├── qdrant.db/
│   └── bm25_db/
├── notebooks/                  # Stage-by-stage prototyping notebooks
│   ├── creating_agentic_wiki.ipynb
│   ├── semantic_retrieval.ipynb
│   ├── lexical_word_match.ipynb
│   ├── reranker.ipynb
│   ├── pre_writing_stage.ipynb
│   ├── rag_benchmark_creation.ipynb
│   └── agentic_wiki_benchmark.ipynb
├── pyproject.toml              # Dependencies managed by uv / pip
└── README.md                   # Project overview & roadmap (this file)
```

---

## Roadmap & Current Status

* **Stage 1: Obsidian Markdown Splicing** — **COMPLETED**
  - Designed the regex-based zone extractor parser separating user-protected author blocks from AI-written dossiers.
* **Stage 2: Database Schema & Hybrid RAG** — **IN PROGRESS**
  - Structured local indices (Qdrant & BM25) and implemented the production code for chronologically gated hybrid search (`core/retrieval/`).
* **Stage 3: Cloud LLM API Client Integration** — **PENDING**
  - Planned setup for connection handling and structured model outputs using Pydantic schemas.
* **Stage 4: State Extractor API Integration** — **PENDING**
  - Planned design of Groq/Llama-based state extraction prompting and API pipelines.
* **Stage 5: LangGraph Agent Orchestration** — **PENDING**
  - Integrating stage 1–4 components into the final multi-agent loop graph.
* **Stage 6: FastAPI Backend & UI Wrapper** — **PENDING**
  - Exposing writing orchestrations as REST API routes and building a frontend control interface.
