# Text-to-SQL RAG Application 🚀

A high-performance Text-to-SQL application that allows users to query a database using natural language. Built with Flask, Streamlit, LangChain, and Ollama (running Mistral), optimized for local GPU inference.

## ✨ Features
- **Nature Language Interface:** Ask questions like "Show me expensive products" and get real SQL results.
- **RAG-Enhanced Accuracy:** Uses ChromaDB vector search to find relevant SQL examples for better logic.
- **Robust Schema Awareness:** Explicitly trained on the specific schema to avoid hallucinations (e.g., handles "out of stock" logic and multi-hop joins correctly).
- **GPU Accelerated:** Configured to use NVIDIA GPUs via Docker for fast inference (~11s response time).
- **Interactive UI:** Streamlit frontend with "Generate" and "Execute" workflows.

## 🛠 Prerequisites
- **Docker Desktop** (Installed & Running)
- **NVIDIA GPU** (Recommended for speed, requires NVIDIA Container Toolkit)
- **4GB+ RAM** allocated to Docker (for Ollama models)

## 🚀 Quick Start

1. **Clone/Open the Repository**
   Ensure you are in the project root directory.

2. **Start Services**
   Run the following command to build and start the entire stack:
   ```bash
   docker-compose up -d
   ```
   *Note: First run may take a few minutes to download the `mistral` model.*

3. **Access the Application**
   Open your browser and navigate to:
   👉 **[http://localhost:8501](http://localhost:8501)**

## 💡 Usage Guide

1. **Enter a Question:** Type your query in the text box.
2. **Generate SQL:** Click the "Generate SQL" button. The AI will analyze the schema and write the query.
3. **Execute:** Click "▶️ Execute Query" to run it against the live SQLite database and see the results table.

### ✅ Verified Sample Queries
Try these to see the system's capabilities:

| Intent | Query to Ask | Expected Behavior |
| :--- | :--- | :--- |
| **Simple Catalog** | "Show me 5 most expensive products" | Queries `products` table directly (Efficient). |
| **Logic/Status** | "Show me products that are out of stock" | Checks `inventory = 0` (Semantic understanding). |
| **Multi-Hop Join** | "List all customers who bought Laptops" | Joins `customers -> orders -> items -> products` correctly. |
| **Aggregation** | "Which state has the most customers?" | Groups by `state` in `customers` table (No hallucinations). |

## 🔧 Architecture

- **Frontend (`frontend/`):** Streamlit app that manages user sessions and API calls.
- **Backend (`backend/`):** Flask API.
  - **`app.py`:** Handles SQL generation prompts, JSON parsing, and Database connections.
  - **`sample.db`:** SQLite database populated with realistic e-commerce data (Jan-May 2023).
  - **ChromaDB:** Vector store for RAG (retrieving similar examples).
- **AI Services:** 
  - **Ollama:** Runs local LLM (`mistral`).
  - **GPU Passthrough:** Configured in `docker-compose.yml`.

## ❓ Troubleshooting

- **"No Response" from AI:** 
  - Check the backend logs: `docker-compose logs backend`.
  - On first run, Ollama might be loading the model into GPU memory (can take ~20s).
  
- **Database Reset:**
  - If you need to reset the data/schema, run:
    ```bash
    docker-compose down -v
    docker-compose up -d
    ```
    This wipes the Docker volumes and re-runs the initialization scripts.

- **"Connection Refused"**:
  - Ensure all containers are running: `docker-compose ps`.
