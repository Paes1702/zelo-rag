#!/bin/sh
set -e

ollama serve &
SERVER_PID=$!

echo "Waiting for Ollama to be ready..."
until ollama list > /dev/null 2>&1; do
  sleep 1
done

for MODEL in "$OLLAMA_CHAT_MODEL" "$OLLAMA_EMBEDDING_MODEL"; do
  if ! ollama list | grep -q "^${MODEL}"; then
    echo "Pulling model: ${MODEL}"
    ollama pull "${MODEL}"
  else
    echo "Model already present: ${MODEL}"
  fi
done

wait $SERVER_PID
