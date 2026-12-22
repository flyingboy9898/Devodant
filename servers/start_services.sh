--- File: start_services.sh ---
#!/bin/bash
set -e

echo "========================================="
echo "  Dev Environment: Starting Llama.cpp + TTS + ASR + LTX + Z-Image-Turbo + RAG + Tool Wrapper"
echo "========================================="

LLAMA_HOST="0.0.0.0"
LLAMA_PORT="8080"
MAX_WAIT=600
WAIT_STEP=5

wait_for_service() {
  local name="$1"
  local url="$2"
  local timeout="$3"

  echo "⏳ Waiting for $name to be ready ($url)..."
  local count=0
  while [ $count -lt $timeout ]; do
    if curl -sf "$url" > /dev/null 2>&1; then
      echo "✅ $name is ready"
      return 0
    fi
    sleep $WAIT_STEP
    count=$((count + WAIT_STEP))
    printf "\r   Waiting... (%ds / %ds)" "$count" "$timeout"
  done
  echo ""
  echo "❌ Timeout! $name is not ready"
  return 1
}

# —— 1️⃣ Qwen3-TTS ——
echo ""
echo "[1/6] Starting Qwen3-TTS..."
(
  source /home/<user>/anaconda3/etc/profile.d/conda.sh
  conda activate qwen3-tts
  cd /home/<user>/Qwen3-TTS/server
  exec python3 app.py
) &
TTS_PID=$!
if ! wait_for_service "Qwen3-TTS" "http://127.0.0.1:8602/health" "$MAX_WAIT"; then
  echo "🛑 Terminating: TTS failed!"
  kill $TTS_PID 2>/dev/null || true
  exit 1
fi

# —— 2️⃣ llama.cpp ——
echo ""
echo "[2/6] Starting llama.cpp..."
(
  cd /home/<user>/llama.cpp
  source llama.cpp-env/bin/activate
  exec /home/<user>/llama.cpp/build/bin/llama-server \
    -m "/home/<user>/model/gguf/Qwen3.5-4B/qwen3.5-4b.gguf" \
    --mmproj "/home/<user>/model/gguf/Qwen3.5-4B/mmproj-bf16.gguf" \
    --host "$LLAMA_HOST" --port "$LLAMA_PORT" --ctx-size 4096 --reasoning off
) &
LLAMA_PID=$!
if ! wait_for_service "llama.cpp" "http://$LLAMA_HOST:$LLAMA_PORT/health" "$MAX_WAIT"; then
  echo "🛑 Terminating: llama failed!"
  kill $LLAMA_PID 2>/dev/null || true
  exit 1
fi


# —— 3️⃣ 4️⃣ Qwen3-ASR, LTX-2 ——
echo ""
echo "[3,4/6] Starting Qwen3-ASR, LTX-2..."
source /home/<user>/anaconda3/etc/profile.d/conda.sh
conda activate qwen3-asr
# 1. Start ASR
cd /home/<user>/Qwen3-ASR
exec python3 asr_server.py &
ASR_PID=$!
# 2. Start LTX-2
cd /home/<user>/LTX-2
exec python3 ltx_server.py &
LTX_PID=$!
# 3. Wait for ASR to start successfully
if ! wait_for_service "Qwen3-ASR" "http://127.0.0.1:8601/health" "$MAX_WAIT"; then
  echo "🛑 Terminating: ASR failed!"
  kill $ASR_PID 2>/dev/null || true
  exit 1
fi
# 4. Wait for LTX-2 to start successfully
if ! wait_for_service "LTX-2 Service" "http://127.0.0.1:8605/health" "$MAX_WAIT"; then
  echo "🛑 Terminating: LTX-2 failed!"
  kill $LTX_PID 2>/dev/null || true
  exit 1
fi

# —— 5️⃣ Chroma RAG Service ——
echo ""
echo "[5/6] Starting Chroma RAG Service (rag_server.py)..."
(
  source /home/<user>/chroma-env/bin/activate
  cd /home/<user>/chroma-env/chroma
  exec python3 rag_server.py
) &
RAG_PID=$!
if ! wait_for_service "RAG Service" "http://127.0.0.1:8603/health" "$MAX_WAIT"; then
  echo "🛑 Terminating: RAG failed!"
  kill $RAG_PID 2>/dev/null || true
  exit 1
fi

# —— 6️⃣ Z-Image-Turbo Service ——
echo ""
echo "[6/6] Starting Z-Image-Turbo Service (zimage_server.py)..."
(
  source /home/<user>/anaconda3/etc/profile.d/conda.sh
  conda activate common_flash-attn
  cd /home/<user>/LTX-2
  exec python3 zimage_server.py
) &
ZIM_PID=$!
if ! wait_for_service "Z-Image-Turbo" "http://127.0.0.1:8606/health" "$MAX_WAIT"; then
  echo "🛑 Terminating: Z-Image-Turbo failed!"
  kill $RAG_PID 2>/dev/null || true
  exit 1
fi

# —— 7️⃣  ——
# 8️⃣
# 9️⃣


# —— Save all PIDs ——
echo "$LLAMA_PID"   > /tmp/services.pid
echo "$TTS_PID"     >> /tmp/services.pid
echo "$ASR_PID"     >> /tmp/services.pid
echo "$LTX_PID"     >> /tmp/services.pid
echo "$RAG_PID"     >> /tmp/services.pid
echo "$ZIM_PID"     >> /tmp/services.pid

echo ""
echo "========================================="
echo "✅ All services started successfully!"
echo "  - llama.cpp     : http://$LLAMA_HOST:$LLAMA_PORT"
echo "  - Qwen3-ASR     : http://127.0.0.1:8601"
echo "  - Qwen3-TTS     : http://127.0.0.1:8602"
echo "  - RAG Service   : http://127.0.0.1:8603"
echo "  - LTX-2         : http://127.0.0.1:8605"
echo "  - Z-Image-Turbo : http://127.0.0.1:8606"
echo "========================================="
echo "📝 View RAG Docs: http://127.0.0.1:8603/docs"
echo "PID File: /tmp/services.pid"
echo ""
echo "💡 Tip: How to test tool calling (optional):"
echo "   python3 /home/<user>/tool-wrapper/server.py --llama-server-url http://localhost:8080"
echo "   → Then enter prompts interactively"
