FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

# Default: run the FastAPI MCP HTTP gateway; override CMD to run stdio MCP or eval_harness CLI
CMD ["uvicorn", "mcp_server.server:create_fastapi_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
