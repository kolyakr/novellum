# Novellum

**Local-First Agentic Narrative Generation & Memory Engine.** Novellum coordinates a stateful multi-agent network (via **LangGraph**) to generate complex, long-form stories. It bridges creative AI writing (cloud APIs) with a reliable local memory and truth layer (Qdrant temporal indices, BM25s keyword search, and Obsidian markdown vault sync) while enforcing strict chronological safety and world-state consistency.

---

## What it does

1. **Ingest / Prompt** — The writer submits a narrative instruction, selecting the active chapter, target tension, timeline coordinate (e.g. 1.0, 2.0), and co-located characters.
2. **Temporal Retrieve** — A hybrid retriever queries local Qdrant (dense vectors) and BM25s (lexical keywords) index stores, enforcing a strict chronological gate (`timeline_position <= T_current`) to prevent temporal leaks (future plot points spoiling past context).
3. **Draft & Reconcile** — The writing agent drafts prose based on the context brief. A Llama-based **State Extractor** extracts structured world-state changes (JSON differentials mapping new events, properties, and relationships).
4. **Audit Loop** — The reconciler runs strict constraint checks on the extracted state (e.g. travel feasibility, item possession, character mortality) and feeds any contradictions to a **Critic Agent** for target rewrites.
5. **Sync & Commit** — Verified scenes are committed to the Qdrant semantic index, and changes are synchronized as human-readable Obsidian-style markdown sheets with frontmatter metadata, AI zones, and chronology logs.

---

## Why it exists

- **Local-First State** — Replaces heavy graph databases (like Neo4j) with a local Obsidian markdown vault. Diffs are spliced into AI-controlled markdown zones, maintaining clean separations from protected user notes.
- **Chronological Gating** — Vector search and keyword indices are temporally filtered so that characters and agents remain completely unaware of subsequent chapters and plot points.
- **Logical Physics** — Prevents narrative errors (e.g. characters teleporting instantly across cities, carrying items they don't own, or reviving the dead) by validating state transitions prior to commit.

---

## Architecture (diagram)

End-to-end multi-agent flow from **Writer Prompt** through **Gated Hybrid RAG**, **Write-Critic-Reconciler loop**, and **Markdown/Vector DB commit**:

```mermaid
graph TD
    User([Writer Input]) -->|Prompt & Chapter Bookmark| Backend[FastAPI Backend / CLI]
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

## Key functionality

| Area                    | What you get                                                                                                                                                                                                                                          |
| :---------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Interactive Studio**  | Reddit-style web application dashboard where you can browse the home feed, view chronology logs, edit directory sheets, and trigger new chapter drafts ([`frontend/src/app/page.tsx`](frontend/src/app/page.tsx)).                                    |
| **Multi-Agent Graph**   | LangGraph orchestration network defining classifier, researcher, writer, critic, and commit nodes ([`core/graph.py`](core/graph.py)).                                                                                                                 |
| **Hybrid Retriever**    | Combines dense Qdrant vector search (`BAAI/bge-large-zh-v1.5`) and sparse BM25s matching with a Cross-Encoder reranker (`cross-encoder/ms-marco-MiniLM-L6-v2`), implementing range-gated temporal constraints ([`core/retrieval/`](core/retrieval/)). |
| **Obsidian Vault Sync** | Regex-based zone-splicing parser to read/write structured YAML frontmatter, protect author notes, and append AI chronological logs ([`core/obsidian_sync.py`](core/obsidian_sync.py)).                                                                |
| **State Extractor**     | Llama 3 API connector utilizing structured JSON outputs to parse narratives into relational events, property sets, and predicate updates ([`core/state_extractor.py`](core/state_extractor.py)).                                                      |
| **API Backend**         | FastAPI backend exposing Rest API endpoints for chapter generation, lore querying, and cascading retcons ([`core/api.py`](core/api.py)).                                                                                                              |

---

## Tech stack

| Layer             | Choices                                                                    |
| :---------------- | :------------------------------------------------------------------------- |
| **Orchestration** | LangGraph, LangChain Core                                                  |
| **Models**        | Groq API (`openai/gpt-oss-120b`, `qwen/qwen3.6-27b`)                       |
| **Databases**     | Qdrant (Temporal Vector DB), bm25s (Lexical search)                        |
| **Frontend**      | Next.js (TypeScript, React hooks), CSS Modules (Sleek Reddit-style design) |
| **Backend**       | Python 3.12+, FastAPI, Uvicorn, Pydantic v2                                |
| **Wiki Vault**    | Local Markdown-as-State (Obsidian API compliant)                           |

---

## Local setup

### 1. Prerequisites
- **Python** 3.12+ (managed via virtualenv or conda)
- **Node.js** + npm (for the Next.js React frontend)
- **Groq API Key** (set as `GROQ_API_KEY` in your environment or `.env` file)

### 2. Install dependencies
Clone the repository and run dependencies installer:
```bash
git clone https://github.com/kolyakr/novellum.git
cd novellum
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt # or manage via uv/pip install
```

### 3. Configure environment
Configure your path settings and credentials in `.env` (copy from `.env.example` if available):
```env
GROQ_API_KEY=your_groq_api_key_here
PATH_TO_STATE_STORE=/Users/nickol/My Fucking Stuff/machine learning/code/novellum/data/agentic_wiki_responses.jsonl
WIKI_ROOT_DIR=/Users/nickol/My Fucking Stuff/machine learning/code/novellum/data/frankenstein-wiki
DB_PATH=/Users/nickol/My Fucking Stuff/machine learning/code/novellum/db/qdrant.db
COLLECTION_NAME=frankenstein
LEXICAL_INDEX_DIR=/Users/nickol/My Fucking Stuff/machine learning/code/novellum/db/bm25_db/frankenstein_index_bm25
```

### 4. Run the Web Application
Launch both the FastAPI REST backend and the Next.js web frontend using the single unified process launcher:
```bash
.venv/bin/python run_app.py
```
Open **[http://localhost:3000](http://localhost:3000)** in your browser.

---

## Repository layout

| Path                                 | Role                                                                                         |
| :----------------------------------- | :------------------------------------------------------------------------------------------- |
| [`core/`](core/)                     | Core narrative modules: graph topology, state extractors, and zone splicers.                 |
| [`core/retrieval/`](core/retrieval/) | Range-gated temporal hybrid search engine (Qdrant semantic + BM25s lexical + Cross-Encoder). |
| [`frontend/`](frontend/)             | Next.js source code (dashboard pages, styling systems, client-side views).                   |
| [`data/`](data/)                     | Output databases, story outputs, Obsidian wikis, and JSONL state response logs.              |
| [`db/`](db/)                         | SQLite, Qdrant, and BM25 local databases.                                                    |
| [`run_app.py`](run_app.py)           | Unified backend/frontend process launcher.                                                   |

---

## Acknowledgements

Built on top of **LangGraph**, **FastAPI**, **Next.js**, **Qdrant**, and **bm25s**.

---

## License

This project is licensed under the **MIT License** — see [`LICENSE`](LICENSE).

Copyright © 2026 @kolyakr.
