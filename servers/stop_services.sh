--- File: stop_services.sh ---
#!/bin/bash
set -e  # Optional: exit on strict failure

echo "========================================="
echo "  Stopping Llama.cpp + TTS + ASR + RAG Services"
echo "========================================="

if [[ ! -f /tmp/services.pid ]]; then
  echo "❌ Error: PID file /tmp/services.pid does not exist"
  exit 1
fi

# Read all PIDs (ensuring empty lines are ignored)
pids=()
while IFS= read -r line || [[ -n "$line" ]]; do
  pid=$(echo "$line" | xargs)  # trim whitespace
  [[ -n "$pid" ]] && pids+=("$pid")
done < /tmp/services.pid

if [[ ${#pids[@]} -eq 0 ]]; then
  echo "⚠️ PID list is empty, cleaning up PID file"
  rm -f /tmp/services.pid
  exit 0
fi

echo "📌 Stopping ${#pids[@]} services (in reverse startup order)..."
echo "   (RAG → LTX → ASR → TTS → llama)"

# Note: PID write order is [llama, TTS, ASR, LTX, RAG]
# So termination order should be [RAG, ASR, TTS, llama] → i.e., iterate array in reverse
for (( i=${#pids[@]}-1; i>=0; i-- )); do
  pid="${pids[i]}"

  # Check if the main process is still running
  if kill -0 "$pid" 2>/dev/null; then
    echo ""
    echo "→ Sending SIGTERM to PID $pid ($(( ${#pids[@]} - i ))/${#pids[@]} process)..."
    
    # [Critical Modification 1] Send SIGTERM to the main process
    kill -TERM "$pid"
    
    # [Critical Modification 2] Also send SIGTERM to all child processes of the main process (to prevent orphan processes)
    pkill -TERM -P "$pid" 2>/dev/null || true

    # Wait up to 10 seconds
    timeout=10
    for (( t=0; t<timeout; t+=2 )); do
      # Check if the main process has exited
      if ! kill -0 "$pid" 2>/dev/null; then
        echo "  ✅ PID $pid has exited gracefully"
        break
      fi
      printf "\r   Waiting for exit... (%ds / %ds)" "$t" "$timeout"
      sleep 2
    done

    # If the main process hasn't exited yet, forcefully kill it and all its child processes
    if kill -0 "$pid" 2>/dev/null; then
      echo ""
      echo "  ⚠️ Process still running → Forcefully terminating (SIGKILL)..."
      kill -9 "$pid" 2>/dev/null || true
      
      # [Critical Modification 3] Forcefully kill all child processes
      pkill -9 -P "$pid" 2>/dev/null || true 
      
      sleep 1
      if ! kill -0 "$pid" 2>/dev/null; then
        echo "  ✅ Forcefully terminated PID $pid"
      else
        echo "  ❌ Failed to terminate PID $pid!"
      fi
    else
      echo ""
    fi
  else
    echo "⚠️ PID $pid is invalid (may have already exited)"
  fi
done

# Clean up PID file
rm -f /tmp/services.pid
echo ""
echo "========================================="
echo "✅ All services have been shut down"
echo "========================================="
