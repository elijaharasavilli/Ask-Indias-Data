# Stage 1: build the website
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python API + database, serving the built website and the MCP server at /mcp
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY etl/ etl/
COPY app/ app/
COPY knowledge/ knowledge/
COPY scripts/ scripts/
COPY evals/questions.yaml evals/scoreboard.yaml evals/
COPY mcp_server/ mcp_server/
COPY data/raw/ data/raw/
RUN python scripts/download_data.py && python -m etl.build
COPY --from=web /web/dist frontend/dist
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.api:app --host 0.0.0.0 --port ${PORT}"]
