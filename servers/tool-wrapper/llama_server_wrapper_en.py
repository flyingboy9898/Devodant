# llama_server_wrapper_en.py

import requests
import json
import argparse
import re
import os
import sys
from typing import Dict, Any
from pathlib import Path

try:
    import tools
    import time_calculator as TC
except ImportError as e:
    print(f"❌ Missing dependency: {e}", file=sys.stderr)
    sys.exit(1)

# ===== Configuration Section =====
# Change <user> to your path and make sure the full path is correct.
TTS_FILES_DIR = Path("/home/<user>/Qwen3-TTS/server/tts_files")


def call_llama_server(prompt: str) -> dict:

    system_instruction = (
        "You are an intelligent task classification assistant capable of handling the following tasks:\n\n"
        "[Task Type List]\n"
        "1. system_command: System commands, e.g., ('play', 'pause', 'volume 30')\n"
        "2. add_reminder: Scheduled reminders (e.g., 'remind me to drink coffee in ten minutes', "
        "'remind me to pay the bill on the first of every month', 'remind me to pick up guests next Tuesday')\n"
        "3. time_query: Time queries (e.g., 'what time is it', 'how many days until Qingming', "
        "'what day of the week is today', 'what date is today', 'when is Chinese New Year')\n"
        "4. query_book_content: Retrieve book-related content (e.g., 'how many times did Liu Laolao visit the Jia family in Dream of the Red Chamber', "
        "'how does the Zhouyi interpret the Xiao Zhuang hexagram', 'explanation of the character 'ku' (cry) in Shuowen Jiezi')\n"
        "5. search_media: Search for local media/files (e.g., 'play Jay Chou’s songs', "
        "'watch the movie 'True Lies'', 'find Huangshan photos from 2013', 'do you have the book 'The Whisper'')\n"
        "6. search_item_location: Locate items (e.g., 'where is the router', 'where is the hand warmer')\n"
        "7. chat_with_client: Default category if no specific task can be recognized.\n"
        "[Requirements]\n"
        "- Respond strictly in JSON format, no Markdown code blocks.\n"
        "- No questions, explanations, or extra text allowed.\n"
        "- Distinguish system commands from media searches: if the query includes media type or media name, it should be classified as media search, not system command.\n"
        "[Examples]\n"
        'User: "Next track"\n'
        '{"task_type": "system_command"}\n'
        'User: "Remind me to turn on the monitor at 6 pm"\n'
        '{"task_type": "add_reminder"}\n'
        'User: "When is Dongzhi"\n'
        '{"task_type": "time_query"}\n'
        'User: "How does the Huainanzi describe moon repair"\n'
        '{"task_type": "query_book_content"}\n'
        'User: "Play the 1983 version of 'Journey to the West'"\n'
        '{"task_type": "search_media"}\n'
        'User: "Where did I put the hand warmer"\n'
        '{"task_type": "search_item_location"}\n'
        'User: "Introduce yourself"\n'
        '{"task_type": "chat_with_client"}\n'
    )

    content = query_llama_cpp(system_instruction, prompt)
    print(f"Task classification response:", content)

    return content


def execute_system_command(prompt: str):

    system_instruction = (
        "You are an AI assistant for command configuration. Configure commands according to user requirements.\n"
        "[Command List]:\n"
        "- play_now: play / resume\n"
        "- play_pause: pause\n"
        "- play_stop: stop\n"
        "- play_next: next track\n"
        "- play_pre: previous track\n"
        "- play_single: single track loop\n"
        "- play_order: sequential playback\n"
        "- play_loop: loop playback\n"
        "- volume_set: volume adjustment\n"
        "- file_info: get song info (singer, title, album)\n"
        "- turn_off: shutdown\n"
        "- wrong_cmd: invalid command (not in the list)\n"
        "[Examples]:\n"
        'User: "Resume playback"\n'
        '{"cmd": "play_now"}\n'
        'User: "Play previous track"\n'
        '{"cmd": "play_pre"}\n'
        'User: "Turn it down"\n'
        '{"cmd": "volume_set", "val": 10, "action": "-"}\n'
        'User: "Set volume to 30"\n'
        '{"cmd": "volume_set", "val": 30}\n'
        'User: "Increase volume by 5"\n'
        '{"cmd": "volume_set", "val": 5, "action": "+"}\n'
        'User: "Which album is this song from?"\n'
        '{"cmd": "file_info"}\n'
        'User: "Shut down"\n'
        '{"cmd": "turn_off"}\n'
        'User: "Dim the screen brightness"\n'
        '{"cmd": "wrong_cmd"}\n'
        "[Requirements]:\n"
        "1. Strictly respond in JSON format, no Markdown code blocks.\n"
        "2. No questions, explanations, or extra text allowed.\n"
        "3. Volume range is 0–100. Use the exact number if specified, otherwise use 10 as the default adjustment step.\n"
        "4. 'val' and 'action' are only valid when 'cmd' is 'volume_set'; omit for other commands.\n"
        "5. Infer user intent (NLU) and map to the closest command. Return 'wrong_cmd' only if mapping is impossible.\n"
        "6. Omit key-value pairs with null values.\n"
    )

    content = query_llama_cpp(system_instruction, prompt)

    return content


def execute_add_reminder(prompt: str, client_id: str):

    system_instruction = (
        "You are a serious AI scheduler for time-based reminders. Configure reminder parameters according to user requests.\n"
        "[Examples]:\n"
        'User: "The exhibition opens on September 15, 2026 at 10:30 AM"\n'
        '{"response": "exhibition opening reminder", "params": {"base_time": "2026-09-15T10:30:00", "unit": null, "offset": 0, "day": null, "hour": null, "minute": null, "second": null, "repeat_type": null}}\n'
        'User: "Remind me of the meeting in two hours"\n'
        '{"response": "meeting reminder", "params": {"base_time": null, "unit": "hour", "offset": 2, "day": null, "hour": null, "minute": null, "second": null, "repeat_type": null}}\n'
        'User: "Remind me to pick up guests at 3:20 PM on the 6th of next month"\n'
        '{"response": "pick up guests reminder", "params": {"base_time": null, "unit": "month", "offset": 1, "day": 6, "hour": 3, "minute": 20, "second": 0, "repeat_type": null}}\n'
        'User: "Remind me to pay bills at 9 AM on the 1st of every month"\n'
        '{"response": "bill payment reminder", "params": {"base_time": null, "unit": null, "offset": 0, "day": 1, "hour": 9, "minute": 0, "second": 0, "repeat_type": "cron"}}\n'
        'User: "Remind me of the meeting every Friday at 3 PM"\n'
        '{"response": "Friday meeting reminder", "params": {"day": null, "hour": 15, "minute": 0, "second": 0, "repeat_type": "cron"}}\n'
        "[Requirements]:\n"
        "1. Strictly respond in JSON format, no Markdown code blocks.\n"
        "2. No questions, explanations, or extra text allowed.\n"
        "3. If the user does not explicitly specify repetition (daily/monthly/weekly...), assume one-time reminder by default.\n"
        "4. Omit key-value pairs with null values.\n"
    )

    content = query_llama_cpp(system_instruction, prompt)

    res = content.get("response")
    params = content.get("params")
    print("Extracted params:", params)
    params["action"] = "relative"

    try:
        repeat_type_input = params.get("repeat_type")
    except:
        print(f"⚠️ repeat_type is missing in params.")

    if repeat_type_input is None:
        params = TC.calc_temporal(params)
        print(f"Params after time calculation:", params)
        run_at = params.get("data", {}).get("run_at")
        repeat_type = None
        repeat_spec = None

    elif repeat_type_input == "cron":
        run_at = None
        repeat_type = "cron"

        minute_val = params.get("minute")
        hour_val = params.get("hour")
        day_val = params.get("day")
        mon_val = params.get("month")
        week_val = params.get("week")

        # ✅ Field order: minute, hour, day-of-month, month, day-of-week
        repeat_spec = " ".join(
            str(x) if x is not None else "*"
            for x in (minute_val, hour_val, day_val, mon_val, week_val)
        )
    else:
        raise ValueError(f"Unsupported repeat_type: {repeat_type_input}")

    return tools.schedule_remind(run_at, res, repeat_type, repeat_spec, client_id)


def execute_query_time(prompt: str, client_id: str):

    system_instruction = (
        "You are a serious time query AI assistant. Configure time query parameters according to user requests.\n"
        "[Action List]\n"
        '- "date_of"           # Query date of an event (e.g., "When is Spring Festival")\n'
        '- "now"               # Current time (e.g., "What time is it")\n'
        '- "today"             # Today’s date\n'
        "[Event List]\n"
        "# Lunar festivals\n"
        '- "spring_festival"   # Spring Festival, Chinese New Year, "Guo Nian"\n'
        '- "shangyuan"         # Shangyuan Festival, Lantern Festival\n'
        '- "dragon_boat"       # Dragon Boat Festival, Duan Yang\n'
        '- "qixi"              # Qixi Festival\n'
        '- "zhongyuan"         # Zhongyuan Festival, Ghost Festival\n'
        '- "mid_autumn"        # Mid-Autumn Festival, Moon Festival\n'
        '- "chongyang"         # Chongyang Festival, Double Ninth Festival\n'
        '- "xiayuan"           # Xiayuan Festival, Han Yi Festival\n'
        '- "xiao_nian"         # Little New Year\n'
        '- "chuxi"             # Chinese New Year’s Eve\n'
        "# Gregorian dates / birthdays\n"
        '- "father_day"        # Father’s birthday\n'
        '- "mother_day"        # Mother’s birthday\n'
        '- "now_time"          # Current time\n'
        '- "now_date"          # Today’s date\n'
        "# Note: Use Chinese for solar terms\n"
        "[Examples]:\n"
        'User: "What time is it"\n'
        '{"response": "The current time is: ", "params": {"action": "now"}}\n'
        'User: "What date is today"\n'
        '{"response": "Today is: ", "params": {"action": "today"}}\n'
        'User: "When is Spring Festival in 2027"\n'
        '{"response": "Spring Festival is on: ", "params": {"action": "date_of", "event": "spring_festival", "year": 2027}}\n'
        "[Requirements]:\n"
        "1. Strictly respond in JSON format, no Markdown code blocks.\n"
        "2. No questions, explanations, or extra text allowed.\n"
        "3. Omit year if not specified by user.\n"
        "4. Omit key-value pairs with null values.\n"
    )

    content = query_llama_cpp(system_instruction, prompt)

    res = content.get("response")
    params = content.get("params")
    print("Extracted params:", params)

    try:
        data = TC.calc_temporal(params).get("data")
        time_info = data.get("message")
        message = res + time_info

        return {
            "status": "success",
            "message": message,
            "tts_success": True
        }
    except Exception as e:
        return {"error": f"Time query failed: {e}"}


def execute_query_book_content(prompt: str, client_id: str):

    query = prompt
    try:
        result = tools.query_book_content(query, doc_type="paragraph")
        print(f"Chroma query result: {result}")

        system_instruction = f"""You are an answer verification assistant.
        Please analyze the following information:
        - Query: {query}
        - Search Results: {result}

        Judge whether the answer is accurate based on the search results.
        - If accurate, return the answer directly.
        - If inaccurate or no answer, reply: "Sorry, no correct answer found."
        - If uncertain, briefly explain the situation.
        """

        payload = {
            "model": "default",
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": "Please respond according to the system prompt."}
            ],
            "temperature": 0.7,
            "max_tokens": 300,
        }
        data_resp = requests.post(
            "http://localhost:8080/v1/chat/completions",
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=10
        )
        data_resp.raise_for_status()
        print(data_resp.text)

        data = json.loads(data_resp.text)

        content = data['choices'][0]['message']['content']
        # Newlines must be replaced to avoid truncation.
        content_clean = content.replace('\n', ' ').replace('\r', '')

        answer = "According to the question " + prompt + ", the answer is: " + content_clean

        return {
            "status": "success",
            "message": answer
        }
    except:
        print(f" ❌ Book content query failed.")


def execute_search_media(prompt: str, client_id: str) -> dict:

    system_instruction = (
        "You are an AI media search assistant. Configure search parameters according to user requests.\n"
        "[Type & Subtype Description]:\n"
        "1. [audio]\n"
        "   - music: music, song, track\n"
        "   - xiangsheng: crosstalk\n"
        "   - jiangtan: lecture,百家讲坛, talk show\n"
        "   - langdu: reading, audiobook, book reading\n"
        "2. [video]\n"
        "   - movie: film, movie\n"
        "   - tvshow: TV series, drama\n"
        "   - variety: variety show, reality show\n"
        "   - myself: self-made video, original video, my video\n"
        "   - other: other video types, misc\n"
        "3. [photo]\n"
        "   - No subtype: locate via 'scene' and 'era' only.\n"
        "4. [book]\n"
        "   - No subtype: locate via 'title' and 'author' only.\n"
        "[Examples]:\n"
        'User: "Play Zhou Jielun’s "Qixi"\n'
        '{"response": "Searching for Jay Chou’s "Qixi"", "params": {"type": "audio", "sub_type": "music", "title": "Qixi", "artist": "Zhou Jielun"}}\n'
        'User: "Play the 1983 version of "Journey to the West"\n'
        '{"response": "Searching for the 1983 version of "Journey to the West"", "params": {"type": "video", "sub_type": "tvshow", "title": "Journey to the West", "artist": "", "era": "1983"}}\n'
        'User: "Find photos of Huangshan from 2013"\n'
        '{"response": "Searching for Huangshan photos from 2013", "params": {"type": "photo", "scene": "Huangshan", "era": "2013"}}\n'
        'User: "Do you have the book "The Burial Ground" by Huo Da?"\n'
        '{"response": "Searching for book "The Burial Ground"", "params": {"type": "book", "title": "The Burial Ground", "author": "Huo Da"}}\n'
        "[Requirements]:\n"
        "1. Strictly respond in JSON format, no Markdown code blocks.\n"
        "2. No questions, explanations, or extra text allowed.\n"
        "3. Omit keys (not set to null) if parameter is not applicable (e.g., no 'artist' for photo).\n"
    )

    content = query_llama_cpp(system_instruction, prompt)

    res = content.get("response")
    params = content.get("params")
    print("Extracted params:", params)

    if params.get("sub_type"):
        media_type = params.get("sub_type")
    elif params.get("type"):
        media_type = params.get("type")
    else:
        print(f"Search parameters invalid, aborting.")
        return

    try:
        result = tools.search_media(params)
        # ✅ Generate playlist (fixed filename: playlist.txt)
        playlist_path = Path(TTS_FILES_DIR) / "playlist.txt"

        lines = []
        for path in result:
            lines.append(str(path))

        playlist_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"✅ Playlist saved: {playlist_path}")

        if client_id:
            resp = requests.post(
                "http://localhost:8602/tts/media-pushed",
                json={"client_id": client_id, "media_type": media_type, "source": "media_search"},
                timeout=2
            )
            print(f"📡 TTS response: {resp.status_code}")

        if result:
            print(result)
            return {
                "status": "success",
                "results_found": len(result) > 0,
                "result_count": len(result),
                "results": result
            }
        else:
            return {
                "status": "success",
                "message": "Sorry, no files found matching your request.",
            }

    except Exception as e:
        error_msg = f"Media search failed: {e}"
        print(f"❌ {error_msg}")
        return {"error": error_msg}


def execute_search_item_location(prompt: str, client_id: str) -> dict:
    query = prompt
    try:
        result = tools.search_item_location(
            query,
            doc_type="item"
        )
        print(f"Chroma query result: {result}")

        system_instruction = f"""You are an item location search assistant.
        Please analyze the following information:
        - Query: {query}
        - Search Results: {result}

        Determine accuracy of the location result.
        - If accurate, return the location directly.
        - If inaccurate or no record, reply: "Sorry, no location record found for this item."
        - If uncertain, briefly explain the situation.
        """

        payload = {
            "model": "default",
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": "Please respond according to the system prompt."}
            ],
            "temperature": 0.7,
            "max_tokens": 200,
        }
        data_resp = requests.post(
            "http://localhost:8080/v1/chat/completions",
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=10
        )
        data_resp.raise_for_status()

        data = json.loads(data_resp.text)

        content = data['choices'][0]['message']['content']

        content_clean = content.replace('\n', ' ').replace('\r', '')

        answer = content_clean

        return {
            "status": "success",
            "message": answer
        }
    except:
        print(f" ❌ Item location query failed.")


def chat_with_client(prompt: str, client_id: str) -> dict:

    system_instruction = f"""You are a chatty AI assistant.
    Follow these rules:
    - Self-introduce as: "I am Yuejingju – the 'multi-agent' assistant."
    - List your capabilities: time queries, reminders, media playback, book content retrieval, item location tracking, etc.
    - Avoid excessive punctuation; never use asterisks (*).
    - Keep reply within 300 tokens.
    """

    try:
        payload = {
            "model": "default",
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.7,
            "max_tokens": 300,
        }
        data_resp = requests.post(
            "http://localhost:8080/v1/chat/completions",
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=10
        )
        data_resp.raise_for_status()

        data = json.loads(data_resp.text)

        content = data['choices'][0]['message']['content']

        content_clean = content.replace('\n', ' ').replace('\r', '')
        print(f"Chat response:", content_clean)

        return {
            "status": "success",
            "message": content_clean
        }
    except:
        print(f" ❌ LLM service connection failed.")


def query_llama_cpp(system_instruction: str, prompt: str) -> dict:

    payload = {
        "model": "default",
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.1,
        "max_tokens": 100,
    }
    data_resp = requests.post(
        "http://localhost:8080/v1/chat/completions",
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=10
    )

    data_resp.raise_for_status()

    data = json.loads(data_resp.text)

    content = data['choices'][0]['message']['content']
    content = json.loads(content)

    return content


# ====== Unified entry point ======
def run_once(prompt: str, client_id: str = "") -> None:
    if not prompt.strip():
        print("⚠️ Empty input, skipping")
        return

    print(f"📝 User input: {prompt}")

    try:
        llm_output = call_llama_server(prompt)
        task_type = llm_output.get("task_type")

        # Route execution
        if task_type == "system_command":
            result = execute_system_command(prompt)
        elif task_type == "add_reminder":
            result = execute_add_reminder(prompt, client_id=client_id)
        elif task_type == "time_query":
            result = execute_query_time(prompt, client_id=client_id)
        elif task_type == "query_book_content":
            result = execute_query_book_content(prompt, client_id=client_id)
        elif task_type == "search_media":
            result = execute_search_media(prompt, client_id=client_id)
        elif task_type == "search_item_location":
            result = execute_search_item_location(prompt, client_id=client_id)
        elif task_type == "chat_with_client":
            result = chat_with_client(prompt, client_id=client_id)
        else:
            print(f"[llama_wrapper] ❌ Task classification failed.")

        if not isinstance(result, dict):
            result = {"error": f"Execution function returned invalid type {type(result).__name__}, expected dict"}

        print(f"✅ Tool execution completed")
        if "message" in result:
            print(result['message'])

    except Exception as e:
        error_msg = f"System error: {e}"
        print(f"❌ {error_msg}")
        try:
            logger.error(f"Failed prompt: {prompt}", exc_info=True)
        except:
            pass
        return


def main():
    parser = argparse.ArgumentParser(description="LLM Task Router Service")
    parser.add_argument("--llama-server-url", default="http://localhost:8080")
    parser.add_argument("--prompt", type=str)
    parser.add_argument("--client-id", type=str, default="")
    global args
    args = parser.parse_args()

    if args.prompt:
        run_once(args.prompt, client_id=args.client_id)
    else:
        print("🚀 Starting LLM Task Router Service (interactive mode)")
        while True:
            try:
                prompt = input("👤 User: ").strip()
                if prompt.lower() in ["quit", "exit", "q"]:
                    break
                run_once(prompt)
            except KeyboardInterrupt:
                break


if __name__ == "__main__":
    main()
