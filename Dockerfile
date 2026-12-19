FROM python:3.14-slim

WORKDIR /app
ENV HF_HOME=/app/.hf PYTHONUNBUFFERED=1

# CPU-only PyTorch keeps the image much smaller
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

# pyproject.toml does not declare these, so they are listed here
RUN pip install --no-cache-dir \
    langgraph langchain-core langchain-openai langchain-text-splitters \
    chromadb sentence-transformers pypdf rank-bm25 mcp \
    fastapi "uvicorn[standard]"

COPY . .
# Editable install so paths relative to the project folder keep working
RUN pip install --no-cache-dir -e .

# Download the embedding model at build time, not on the first request
RUN python -c "from sentence_transformers import SentenceTransformer; from delivery_copilot.config import get_settings; SentenceTransformer(get_settings().embedding_model)"

EXPOSE 8000
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
