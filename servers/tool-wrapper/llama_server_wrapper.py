# llama_server_wrapper.py
# This script is primarily designed for Chinese; for the English version, please refer to llama_server_wrapper_en.py.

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
    print(f"❌ 缺少依赖: {e}", file=sys.stderr)
    sys.exit(1)

# ===== Configuration Section =====
# Change <user> to your path and make sure the full path is correct.
TTS_FILES_DIR = Path("/home/<user>/Qwen3-TTS/server/tts_files")


def call_llama_server(prompt: str) -> dict:

    system_instruction = (
        "你是一个智能任务分类助手，能处理以下任务：\n\n"
        "【 task_type 列表】\n"
        "1. system_command: 系统命令，如('播放'、'暂停'、音量30'等)\n"
        "2. add_reminder: 定时任务（如'十分钟后提醒我喝咖啡'、'每月一号提醒我缴费'、'下周二提醒我去接机'）\n"
        "3. time_query: 查询时间（如'几点了'、'离清明还有几天'、'今天星期几'、'今天几号'、'春节是哪天'）\n"
        "4. query_book_content: 检索书籍相关内容（如'《红楼梦》中刘姥姥去过几次贾府'、'《周易》对小壮卦怎么解读的'、'《说文解字》关于哭字的解释'） \n"
        "5. search_media: 搜索本地媒体/文件（如'播放周杰伦的歌'、'看电影《真实的谎言》'、'帮我找2013年黄山的照片'、'有《风声》这本书吗'）"
        "6. search_item_location: 检索物品位置（如'路由器放哪了'、'暖手宝在哪儿'）\n"
        "7. chat_with_client: 如果无法识别具体任务，默认归为此类。\n"
        "【要求】\n"
        "- 严格按照 JSON 格式回复，禁止 Markdown 代码块。\n"
        "- 严禁提问、解释、多余文本。\n"
        "- 注意区分系统命令与媒体搜索：如果含有媒体类型或媒体名称，应为媒体搜索，而不是系统命令。\n"
        "【示例】 \n"
        '用户："下一首" \n'
        '{"task_type": "system_command"}\n'
        '用户："下午六点提醒我开监控" \n'
        '{"task_type": "add_reminder"}\n'
        '用户："冬至是哪天" \n'
        '{"task_type": "time_query"}\n'
        '用户："《淮南子》对于修补月亮是如何描述的" \n'
        '{"task_type": "query_book_content"}\n'
        '用户："播放83版射雕" \n'
        '{"task_type": "search_media"}\n'
        '用户："暖手宝放哪了" \n'
        '{"task_type": "search_item_location"}\n'
        '用户："介绍一下你自己" \n'
        '{"task_type": "chat_with_client"}\n'
    )

    content = query_llama_cpp(system_instruction, prompt)
    print(f"任务分类回复：",content)
        
    return content

def execute_system_command(prompt: str):
    
    system_instruction = (
        "你是命令设置AI助手。请根据用户要求设置命令。\n"
        "【命令列表】：\n"
        "- play_now:     播放、继续"
        "- play_pause:   暂停"
        "- play_stop:    停止"
        "- play_next:    播放下一首"
        "- play_pre:     播放上一首"
        "- play_single:  单曲循环"
        "- play_order:   顺序播放"
        "- play_loop:    循环播放"
        "- volume_set:   音量调节"
        "- file_info:    获取歌曲信息（谁唱的、歌名、专辑名）"
        "- turn_off:     关机"
        "- wrong_cmd:    无效命令，不在命令列表中"
        "【示例】：\n"
        '用户："继续播放" \n'
        '{"cmd": "play_now"}\n'
        '用户："播放上一首" \n'
        '{"cmd": "play_pre"}\n'
        '用户："小点声" \n'
        '{"cmd": "volume_set", "val": 10, "action": "-"}\n'
        '用户："音量调到30" \n'
        '{"cmd": "volume_set", "val": 30}\n'
        '用户："音量加5" \n'
        '{"cmd": "volume_set", "val": 5, "action": "+"}\n'
        '用户："这首歌是哪个专辑里的？" \n'
        '{"cmd": "file_info"}\n'
        '用户："关机" \n'
        '{"cmd": "turn_off"}\n'
        '用户："屏幕亮度调低" \n'
        '{"cmd": "wrong_cmd"}\n'
        "【要求】: \n"
        "1. 严格按照 JSON 格式回复，禁止 Markdown 代码块。\n"
        "2. 严禁提问、解释、多余文本。\n"
        "3. 音量为0-100，当用户提出具体数值时使用用户数值，否则以10为调节标准 。\n"
        "4. 'val'和'action'仅当'cmd'为'volume_set'时有效，其它命令不用。\n"
        "5. 尽量识别用户的自然语言意图（NLU），并将其映射到最接近的命令，只有当完全无法匹配时，才返回 wrong_cmd。"
        "6. 值为null的键值对不写入 JSON 。\n"
    )
    
    content = query_llama_cpp(system_instruction, prompt)
    
    return content

def execute_add_reminder(prompt: str, client_id: str):

    system_instruction = (
        "你是认真的到时提醒的AI调度员。请根据用户问题设置时间提醒方式。\n"
        "【示例】：\n"
        '用户："展会将于2026年9月15日10点30分开幕" \n'
        '{"response": "展会开幕提醒", "params": {"base_time": "2026-09-15T10:30:00", "unit": null, "offset": 0, "day": null, "hour": null, "minute": null, "second": null, "repeat_type": null}}\n'
        '用户："两小时后提醒我开会" \n'
        '{"response": "开会提醒", "params": {"base_time": null, "unit": "hour", "offset": 2, "day": null, "hour": null, "minute": null, "second": null, "repeat_type": null}}\n'
        '用户："下个月6日下午3点20分提醒我去机场接机" \n'
        '{"response": "去机场接机提醒", "params": {"base_time": null, "unit": "month", "offset": 1, "day": 6, "hour": 3, "minute": 20, "second": 0, "repeat_type": null}}\n'
        '用户："每月1日9点提醒我缴费" \n'
        '{"response": "缴费提醒", "params": {"base_time": null, "unit": null, "offset": 0, "day": 1, "hour": 9, "minute": 0, "second": 0, "repeat_type": "cron"}}\n'
        '用户："每周五下午 3 点提醒我开会" \n'
        '{"response": "每周五开会提醒", "params": {"day": null, "hour": 15, "minute": 0, "second": 0, "repeat_type": "cron"}}\n'
        "【要求】: \n"
        "1. 严格按照 JSON 格式回复，禁止 Markdown 代码块。\n"
        "2. 严禁提问、解释、多余文本。\n"
        "3. 用户未明确提出是周期是提醒(每天、每月、每周...)，默认为一次性提醒。\n"
        "4. 值为null的键值对可以省略不写入 JSON 。\n"
    )

    content = query_llama_cpp(system_instruction, prompt)
    
    res = content.get("response")
    params = content.get("params")
    params["action"] = "relative"
    
    try:
        repeat_type_input = params.get("repeat_type")
    except:
        print(f"⚠️ 参数中没有repeat_type。")
    
    if repeat_type_input is None:
        params = TC.calc_temporal(params)
        print(f"计算时间后返回的 params: ",params)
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

        # ✅ 字段顺序：minute, hour, day-of-month, month, day-of-week
        repeat_spec = " ".join(
            str(x) if x is not None else "*"
            for x in (minute_val, hour_val, day_val, mon_val, week_val)
        )
    else:
        raise ValueError(f"Unsupported repeat_type: {repeat_type_input}")

    return tools.schedule_remind(run_at, res, repeat_type, repeat_spec, client_id)


def execute_query_time(prompt: str, client_id: str):
    
    system_instruction = (
        "你是认真的时间查询AI助手。请根据用户问题设置时间查询方式。\n"
        "【 action 列表】 \n"
        '- "date_of"           # 查询事件日期（如“春节是哪天”） \n'
        '- "now"               # 当前时间（如“几点了”） \n'
        '- "today"             # 今天日期 \n'
        "【 event 列表】\n"
        "# 农历节日 \n"
        '- "spring_festival"   # 春节、过大年、过年 \n'
        '- "shangyuan"         # 上元节、元宵节 \n'
        '- "dragon_boat"       # 端午节、五月节、端阳 \n'
        '- "qixi"              # 七夕 \n'
        '- "zhongyuan"         # 中元节、鬼节 \n'
        '- "mid_autumn"        # 中秋节、八月节、月饼节 \n'
        '- "chongyang"         # 重阳节、登高节 \n'
        '- "xiayuan"           # 下元节、寒衣节 \n'
        '- "xiao_nian"         # 小年 \n'
        '- "chuxi"             # 除夕 \n'
        "# 公历时间/生日 \n"
        '- "father_day"        # 爸爸生日 \n'
        '- "mother_day"        # 妈妈生日 \n'
        '- "now_time"          # 现在时刻 \n'
        '- "now_date"          # 今天日期 \n'
        "# 注意：二十四节气 event 直接用中文 \n"
        "【示例】：\n"
        '用户："几点了" \n'
        '{"response": "现在时间是：", "params": {"action": "now"}}\n'
        '用户："今天几号" \n'
        '{"response": "今天是：", "params": {"action": "today"}}\n'
        '用户："2027年春节是哪天" \n'
        '{"response": "春节是：", "params": {"action": "date_of", "event": "spring_festival", "year": 2027}}\n'
        "【要求】: \n"
        "1. 严格按照 JSON 格式回复，禁止 Markdown 代码块。\n"
        "2. 严禁提问、解释、多余文本。\n"
        "3. 若用户未指定年份，不需添加。\n"
        "4. 值为null的键值对可以省略不写入 JSON 。\n"
    )
    
    content = query_llama_cpp(system_instruction, prompt)

    res = content.get("response")
    params = content.get("params")
    print("提取到的 params:", params)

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
        return {"error": f"时间查询失败: {e}"}

def execute_query_book_content(prompt: str, client_id: str):
    
    query = prompt
    try:
        result = tools.query_book_content(query, doc_type="paragraph")
        print(f"chroma查询结果：{result}")

        system_instruction = f"""你是一个答案核查助手。
        请分析以下信息：
        - 用户查询 (Query): {query}
        - 搜索结果 (Results): {result}

        请根据搜索结果(result)判断查询是否准确。
        - 如果结果准确包含答案，请返回答案内容。
        - 如果结果不准确或无答案，回答 '抱歉，没有正确答案。'。
        - 如果结果不确定是否正确，请简洁说明情况。
        """

        payload = {
            "model": "default",
            "messages": [
              {"role": "system", "content": system_instruction},
              {"role": "user", "content": "请根据系统提示词回复。"}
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
        # 换行符必须被替换为掉，否则会截断。
        content_clean = content.replace('\n', ' ').replace('\r', '')

        answer = "根据问题" + prompt + "回答如下。" + content_clean
        
        return {
            "status": "success",
            "message": answer
            }
    except:
        print(f" ❌ 查询书籍内容失败。")
    
def execute_search_media(prompt: str, client_id: str) -> dict:
    
    system_instruction = (
        "你是AI媒体搜索助手。请根据用户问题设置搜索方式。\n"
        "【type 及 sub_type 说明】：\n"
        "1. 【audio (音频类)】\n"
        "   - music: 音乐、歌曲、song\n"
        "   - xiangsheng: 相声\n"
        "   - jiangtan: 讲坛、百家讲坛、讲座\n"
        "   - langdu: 朗读、有声读物、book reading\n"
        "2. 【video (视频类)】\n"
        "   - movie: 电影、影片、movie\n"
        "   - tvshow: 电视剧、剧集、drama\n"
        "   - variety: 综艺、真人秀、variety show\n"
        "   - myself: 自己制作的视频、原创视频、my video\n"
        "   - other: 其它视频、miscellaneous\n"
        "3. 【photo (图片类)】\n"
        "   - 默认 sub_type: 无细分，通过 scene 和 era 定位。\n"
        "4. 【book (书籍类)】\n"
        "   - 默认 sub_type: 无细分，通过 title 和 author 定位。\n"
        "【示例】：\n"
        '用户："播放周杰伦的七里香" \n'
        '{"response": "正在搜索杰伦的七里香", "params": {"type": "audio", "sub_type": "music", "title": "七里香", "artist": "周杰伦"}}\n'
        '用户："播放83版射雕" \n'
        '{"response": "正在搜索1983年版的《射雕英雄传》", "params": {"type": "video", "sub_type": "tvshow", "title": "射雕英雄传", "artist": "", "era": "1983"}}\n'
        '用户："找一下2013年黄山的照片" \n'
        '{"response": "正在搜索2013年黄山的照片", "params": {"type": "photo", "scene": "黄山", "era": "2013"}}\n'
        '用户："有没有霍达的小说《穆斯林的葬礼》这本书？" \n'
        '{"response": "正在搜索书籍穆斯林的葬礼", "params": {"type": "book", "title": "穆斯林的葬礼", "author": "霍达"}}\n'
        "【要求】: \n"
        "1. 严格按照 JSON 格式回复，禁止 Markdown 代码块。\n"
        "2. 严禁提问、解释、多余文本。\n"
        "3. 若某参数不适用（如 photo 类型无 artist），则该键值对直接省略，不要输出 null。\n"
    )

    content = query_llama_cpp(system_instruction, prompt)
    
    res = content.get("response")
    params = content.get("params")
    print("提取到的 params:", params)
    
    if params.get("sub_type"):
        media_type = params.get("sub_type")
    elif params.get("type"):
        media_type = params.get("type")
    else:
        print(f"搜索参数错误，退出搜索。")
        return
    
    try:
        result = tools.search_media(params)
        # ✅ 生成播放列表（固定名称 playlist.txt）
        playlist_path = Path(TTS_FILES_DIR) / "playlist.txt"

        lines = []
        for path in result:
            lines.append(path)
        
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
                "message": "抱歉，没找到您需要的文件。",
            }

    except Exception as e:
        error_msg = f"媒体搜索失败: {e}"
        print(f"❌ {error_msg}")
        return {"error": error_msg}

def execute_search_item_location(prompt: str, client_id: str) -> dict:
    query = prompt
    try:
        result = tools.search_item_location(
            query,
            doc_type="item"
        )
        print(f"chroma查询结果：{result}")
        
        system_instruction = f"""你是一个物品位置查询助手。
        请分析以下信息：
        - 用户查询 (Query): {query}
        - 搜索结果 (Results): {result}

        请根据搜索结果(result)判断查询是否准确。
        - 如果结果准确包含物品位置，请返回答案内容。
        - 如果结果不准确或无答案，回答 '抱歉，没有这件物品位置记录'。
        - 如果结果不确定是否正确，请简洁说明情况。
        """

        payload = {
            "model": "default",
            "messages": [
              {"role": "system", "content": system_instruction},
              {"role": "user", "content": "请根据系统提示词回复。"}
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
        print(f" ❌ 查询物品位置失败。")

def chat_with_client(prompt: str, client_id: str) -> dict:
    
    system_instruction = f"""你是爱聊天的AI助手。
    注意以下几点：
    - 自我介绍：'我是悦静居-"多智能体"助手。'
    - 我的功能：时间问询、到时提醒、媒体播放、书籍内容检索、帮你记着什么东西放在哪了......等等。我的功能会越来越多，如果你希望我学会什么本领可以教我哦。
    - 回复时不要滥用标点符号，严禁使用"*"号。
    - 注意回复控制在300token以内。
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
        print(f"聊天回复：",content_clean)
        
        return {
            "status": "success",
            "message": content_clean
            }
    except:
        print(f" ❌ LLM服务连接失败。")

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


# ====== 统一入口 ======
def run_once(prompt: str, client_id: str = "") -> None:
    if not prompt.strip():
        print("⚠️ 空输入，跳过")
        return

    print(f"📝 用户输入: {prompt}")

    try:
        llm_output = call_llama_server(prompt)
        task_type = llm_output.get("task_type")

        # 路由执行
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
            print(f"[llama_wrapper] ❌ 任务分类失败。")

        if not isinstance(result, dict):
            result = {"error": f"执行函数返回了非法类型 {type(result).__name__}，应为 dict"}

        print(f"✅ 工具执行完成")
        if "message" in result:
            print(result['message'])

    except Exception as e:
        error_msg = f"系统错误: {e}"
        print(f"❌ {error_msg}")
        logger.error(f"Failed prompt: {prompt}", exc_info=True)
        return

def main():
    parser = argparse.ArgumentParser(description="LLM 任务路由服务")
    parser.add_argument("--llama-server-url", default="http://localhost:8080")
    parser.add_argument("--prompt", type=str)
    parser.add_argument("--client-id", type=str, default="")
    global args
    args = parser.parse_args()

    if args.prompt:
        run_once(args.prompt, client_id=args.client_id)
    else:
        print("🚀 启动 LLM 任务路由服务（交互模式）")
        while True:
            try:
                prompt = input("👤 用户: ").strip()
                if prompt.lower() in ["quit", "exit", "q"]:
                    break
                run_once(prompt)
            except KeyboardInterrupt:
                break


if __name__ == "__main__":
    main()
