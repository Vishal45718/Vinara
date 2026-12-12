FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --system --no-create-home edge

WORKDIR /app
COPY edge_proxy.py /app/edge_proxy.py

USER edge
EXPOSE 9080

CMD ["python3", "/app/edge_proxy.py"]
