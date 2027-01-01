FROM python:3.13-alpine
RUN adduser -D -u 1000 mcp && install -d -m 755 /app && install -d -o mcp -g mcp -m 700 /data
COPY --chmod=644 mcp.py /app/mcp.py
ENV MCP_SOCKET=/data/mcp.sock
VOLUME /data
USER mcp
ENTRYPOINT ["python3", "/app/mcp.py"]
CMD ["stdio"]
