# -*- coding: utf-8 -*-
"""
time_calculator.py —— 时间计算服务
✅ 功能：接收结构化任务数据，返回精确时间计算结果
✅ 不处理自然语言！由 llama_server_wrapper.py / tools.py / 上游模块负责解析
✅ 支持：节日、节气、生日、农历事件、相对时间（分钟/小时/天/周/月/年）
"""


from datetime import datetime, date, time, timedelta
from dateutil.relativedelta import relativedelta
from dateutil.parser import isoparse
import requests

from cnlunar import Lunar
from ephem_24jieqi import jq

llama_url = "http://localhost:8080/v1/completions"

# ======== 全局定义 ========
FESTIVAL_LUNAR = {
    "春节": (1, 1), "上元": (1, 15), "二月二": (2, 2), "三月三": (3, 3),
    "五月节": (5, 5), "七夕": (7, 7), "中元": (7, 15), "中秋节": (8, 15),
    "重阳": (9, 9), "下元": (10, 15), "小年": (12, 23), "除夕": (12, 30)
}
BIRTHDAYS = {
    "父亲生日": (3, 15),
    "母亲生日": (6, 20),
}
SOLAR_TERMS = [
    "小寒", "大寒", "立春", "雨水", "惊蛰", "春分",
    "清明", "谷雨", "立夏", "小满", "芒种", "夏至",
    "小暑", "大暑", "立秋", "处暑", "白露", "秋分",
    "寒露", "霜降", "立冬", "小雪", "大雪", "冬至"
]

# ======== 英文 key 映射（供 LLM 调用） ========
# 说明：LLM 将自然语言映射为以下 key（如"春节" → "spring_festival"）
EVENT_MAP = {
    # 农历节日 → 英文 key
    "spring_festival": ("lunar", 1, 1),          # 春节
    "shangyuan": ("lunar", 1, 15),               # 上元
    "er_yue_er": ("lunar", 2, 2),                # 二月二
    "san_yue_san": ("lunar", 3, 3),              # 三月三
    "dragon_boat": ("lunar", 5, 5),              # 五月节 = 端午
    "zhongyuan": ("lunar", 7, 15),               # 中元
    "mid_autumn": ("lunar", 8, 15),              # 八月节 = 中秋
    "chongyang": ("lunar", 9, 9),                # 重阳
    "xiayuan": ("lunar", 10, 15),                # 下元
    "xiao_nian": ("lunar", 12, 23),              # 小年
    "chuxi": ("lunar", 12, 30),                  # 除夕（注意：可能为29日）

    # 公历节日/生日 → 英文 key
    "first_day": ("solar", 1, 1),              # 元旦
    "may_day": ("solar", 5, 1),                # 五一/劳动节
    "national_day": ("solar", 10, 1),          # 十一/国庆/国庆节
    "father_day": ("solar", 3, 15),            # 父亲/父亲生日
    "mother_day": ("solar", 6, 20),            # 母亲/母亲生日

    # 注意：节气不通过此 map，单独处理（见 get_solar_term_date）
}

# ======== 辅助函数 ========
def _to_solar(lunar_year, lunar_month, lunar_day, is_leap=False):
    """✅ 用 cnlunar 实现安全农历→公历转换"""
    try:
        lunar_obj = Lunar.fromLunar(lunar_year, lunar_month, lunar_day, is_leap)
        return lunar_obj.solarDate  # 返回 datetime.date 对象
    except Exception:
        return None

def _calc_chuxi(year):
    """除夕：农历12月最后一天（可能是29或30日）"""
    # 先试30日
    dt = _to_solar(year, 12, 30)
    if dt is not None:
        return dt
    # 否则29日（小月）
    return _to_solar(year, 12, 29)

def _get_solar_term_date(term_name):
    """节气日期（近似公式，误差 ≤1天）"""
    if term_name in SOLAR_TERMS:
        date_str = jq(term_name) # 需要转换成标准UTC时间格式
        date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        return date_obj
    else:
        raise ValueError(f"未知节气: {term_name}")

def _get_event_date(event_key, year, now_date):
    """获取事件公历日期，若已过则返回明年"""

    if event_key in SOLAR_TERMS:
        dt = _get_solar_term_date(event_key)
        return dt # 需要转换成UTC标准时间格式

    # 通用事件（KEYMAP）
    if event_key not in EVENT_MAP:
        raise ValueError(f"未知事件: {event_key}")
    
    etype, month, day = EVENT_MAP[event_key]
    if etype == "lunar":
        dt = _to_solar(year, month, day)
        if dt is None:
            # 无效农历日期（如除夕可能为29日），特殊处理
            if event_key == "chuxi":
                dt = _calc_chuxi(year)
            else:
                raise ValueError(f"无效农历日期: {year}-{month}-{day}")
    else:  # solar
        dt = date(year, month, day)
    
    # 若已过，返回明年
    if dt < now_date:
        return _get_event_date(event_key, year + 1, now_date)
    return dt

    # ✅ 新增：农历生日（优先于 EVENT_MAP）
    if event_key in BIRTHDAYS_LUNAR:
        lunar_month, lunar_day = BIRTHDAYS_LUNAR[event_key]
        dt = _to_solar(year, lunar_month, lunar_day)
        if dt is None:
            return {"success": False, "error": f"无效农历生日: {year}-{lunar_month}-{lunar_day}"}
        if dt < now_date:
            return _get_event_date(event_key, year + 1, now_date)
        return dt

# ======== 主计算函数 ========
def calc_temporal(data: dict) -> dict:
    """
    核心计算函数。
    
    接收结构化输入（由 LLM 解析后提供）：
      {"action": "countdown_days", "event": "spring_festival", "now_date": date(2026,9,5)}
      {"action": "date_of", "event": "spring_festival", "year": 2026}
      {"action": "diff", "event1": "mid_autumn", "event2": "spring_festival", "year": 2026}
      {"action": "relative", "unit": "天", "value": 2}  # 相对时间
      {"action": "now"}  # 当前时间
    
    返回统一结构：
      {
        "success": True,
        "data": {...}  # 计算结果
      }
      或
      {
        "success": False,
        "error": "错误信息"
      }
    """
    try:
        now_date = date.today()
        action = data.get("action")

        # ✅ 操作1：倒计时（还有几天/多久），未应用。
        if action == "countdown_days":
            event = data.get("event")
            if not event:
                return {"success": False, "error": "缺少 event 参数"}
            
            target_date = _get_event_date(event, now_date.year, now_date)
            diff = (target_date - now_date).days
            
            return {
                "success": True,
                "data": {
                    "diff_days": diff,
                    "target_date": str(target_date),
                    "event": event,
                    "message": f"距离{event}还有 {diff} 天（{target_date}）"
                }
            }
        
        # ✅ 操作2：获取事件时间（什么时候）
        elif action == "date_of":
            event = data.get("event")
            if data.get("year") == None:
                year = now_date.year
            else:
                year = int(data.get("year"))
            
            # 节气特殊处理
            if event in SOLAR_TERMS:
                target_date = _get_solar_term_date(event) # 需要转换成标准UTC时间格式
            else:
                # 通用农历/公历事件
                if event not in EVENT_MAP:
                    return {"success": False, "error": f"未知事件: {event}"}

                etype, month, day = EVENT_MAP[event]
                if etype == "lunar":
                    if event == "chuxi":
                        target_date = _calc_chuxi(year)
                    else:
                        target_date = _to_solar(year, month, day)
                        if target_date is None:
                            return {"success": False, "error": f"无效农历日期: {year}-{month}-{day}"}
                else:
                    target_date = date(year, month, day)
            
                # 检查今年的 target_date 是否已过
                if target_date < now_date:
                    etype, month, day = EVENT_MAP[event]
                    year += 1
                    if etype == "lunar":
                        if event == "chuxi":
                            target_date = _calc_chuxi(year)
                        else:
                            target_date = _to_solar(year, month, day)
                            if target_date is None:
                                return {"success": False, "error": f"无效农历日期: {year}-{month}-{day}"}
                    else:
                        target_date = date(year, month, day)

            # ✅ 计算剩余天数（注意：target_date 是 date 类型，now_date 也应为 date）
            # 若 now_date 是 datetime，用 .date()
            now = now_date if isinstance(now_date, date) else now_date.date()
            delta_days = (target_date - now).days

            if delta_days == 0:
                message = f"{year}年{target_date.month}月{target_date.day}日，就是今天！🎉"
            else:
                message = f"{year}年{target_date.month}月{target_date.day}日，还有{delta_days}天。"

            return {
                "success": True,
                "data": {
                    "date": str(target_date),
                    "year": year,
                    "event": event,
                    "message": f"{year}年{target_date.month}月{target_date.day}日，还有{delta_days}天。"
                }
            }
        
        # ✅ 操作3：两个事件间隔（X和Y差几天），未应用。
        elif action == "diff": 
            e1 = data.get("event1")
            e2 = data.get("event2")
            year = data.get("year") or now_date.year
            
            if not e1 or not e2:
                return {"success": False, "error": "缺少 event1 或 event2"}
            
            d1 = _get_event_date(e1, year, now_date)
            d2 = _get_event_date(e2, year, now_date)
            
            # 若第一个事件在第二个之后，则第二个可能在明年
            if d1 > d2:
                d2_next = _get_event_date(e2, year + 1, now_date)
                diff = (d2_next - d1).days
            else:
                diff = (d2 - d1).days
            
            return {
                "success": True,
                "data": {
                    "diff_days": diff,
                    "event1": e1,
                    "event2": e2,
                    "message": f"{e1} 和 {e2} 相隔 {diff} 天"
                }
            }
        
        # ✅ 操作4：相对时间（两分钟后/五天后/下周二等）
        elif action == "relative":
            return _calc_next_relative(data)
        
        # ✅ 操作5：当前时间（"现在几点"）
        elif action == "now":
            now = datetime.now()
            return {"success": True, "data": {"message": f"{now.hour}点{now.minute}分"}}

        # ✅ 操作6：今天日期（"今天几号"）
        elif action == "today":
            # ✅ 统一转为 datetime
            today = date.today()
            dt = datetime(today.year, today.month, today.day)
            
            lunar = Lunar(dt)

            # 📌 关键字段映射
            lunar_month = lunar.lunarMonth
            lunar_day = lunar.lunarDay
            is_leap = lunar.isLunarLeapMonth

            # 中文农历字符串
            lunar_day_str = lunar.lunarDayCn  # 如 "廿七"、"初一"
            lunar_month_cn_raw = lunar.lunarMonthCn  # 如 "七月小" / "八月大"
            lunar_month_str = lunar_month_cn_raw.replace("小", "").replace("大", "")

            if is_leap:
                month_map = ["正月", "二月", "三月", "四月", "五月", "六月", 
                             "七月", "八月", "九月", "十月", "冬月", "腊月"]
                lunar_month_str = f"闰{month_map[lunar_month - 1][:-1]}"
                
            # === 公历节日（仅元旦/五一/十一）===
            PUBLIC_HOLIDAYS = {
                (1, 1): "元旦",
                (5, 1): "五一国际劳动节",
                (10, 1): "国庆节"
            }
            public_fests = [name for (m, d), name in PUBLIC_HOLIDAYS.items() 
                if (today.month, today.day) == (m, d)]

            # 其他字段
            weekday = lunar.weekDayCn
            zodiac = lunar.chineseYearZodiac
            gan_zhi_year = lunar.year8Char
            
            # 节气（v1.2.x 用 todaySolarTerms，值如 '白露' 或 '无'）
            solar_term = lunar.todaySolarTerms if lunar.todaySolarTerms != "无" else ""

            # 宜忌
            suit_list = lunar.goodThing or []
            taboo_list = lunar.badThing or []

            # 🌟 生成自然语言（增强版）
            suit_str = f" 宜：{','.join(suit_list)}" if suit_list else ""
            taboo_str = f" 忌：{','.join(taboo_list)}" if taboo_list else ""
            # ✅ 节气处理：仅非空时输出
            solar_term = lunar.todaySolarTerms if lunar.todaySolarTerms != "无" else ""

            parts = [
                f"{today.month}月{today.day}号，{weekday}",
                f"农历{gan_zhi_year}{zodiac}年{lunar_month_str}{lunar_day_str}日"
            ]

            if suit_list:
                parts.append(f"宜：{','.join(suit_list)}")
            if taboo_list:
                parts.append(f"忌：{','.join(taboo_list)}")

            # 检查节气/节日
            def get_lunar_festivals(lunar):
                lunar_month = lunar.lunarMonth
                lunar_day = lunar.lunarDay
                festivals = []
                
                # 优先处理除夕（腊月29或30日）
                if lunar_month == 12 and lunar_day in (29, 30):
                    festivals.append("除夕")
                else:
                    for name, (m, d) in FESTIVAL_LUNAR.items():
                        if name != "除夕" and lunar_month == m and lunar_day == d:
                            festivals.append(name)
                
                return festivals

            lunar_fests = get_lunar_festivals(lunar)

            # 合并节日（公历在前，农历在后）
            fest_list = public_fests + lunar_fests

            # 插入到文本（仅当有节日时）
            if fest_list:
                parts.append(f"今天是{'、'.join(fest_list)}")

            if solar_term:  # 只在节气非空时添加
                parts.append(f"今天是二十四节气中的（{solar_term}）")
                
            # 调用 LLM 生成祝福语（带古诗词/楹联风格）
            wishes = ""
            try:
                if fest_list or solar_term:
                    if fest_list:
                        desc = fest_list
                    elif solar_term:
                        desc = solar_term
                    elif fest_list and solar_term:
                        desc = fest_list.append(solar_term)
                        
                    prompt = (
                        f"请为「{desc}」创作吉祥祝福语，要求："
                        f"总字数≤100字，引用古诗词名句或七言/五言楹联，适合节日/节气氛围。"
                        f"直接输出祝福语，不要其它多余解释。"
                    )
                    today_payload = {
                        "model": "default",
                        "prompt": prompt,
                        "max_tokens": 100,
                        "temperature": 0.8,
                        "stop": ["### User:"]
                    }
                    response = requests.post(llama_url, json=today_payload, timeout=5)
                    if response.status_code == 200:
                        wishes = response.json().get("choices", [{}])[0].get("text", "").strip()
                        if not wishes.endswith("。") and wishes:
                            wishes += "。"
                    else:
                        wishes = "愿您福寿安康，万事如意。"
            except Exception as e:
                wishes = "愿您福寿安康，万事如意。"
                
            if wishes != "":
                parts.append(wishes)

            text = "，".join(parts)
            
            if text.endswith("，"):
                text = text.rstrip("，") + "。"
            elif not text.endswith("。"):
                text = text + "。"

            text = text.replace(" ，", "，").replace("。 ", "。").rstrip()

            return {
                "success": True,
                "data": {
                    "date": str(today),
                    "weekday": weekday,
                    "lunar_month": lunar_month,
                    "lunar_day": lunar_day,
                    "lunar_is_leap": is_leap,
                    "lunar_month_cn": lunar_month_str,
                    "lunar_day_cn": lunar_day_str,
                    "gan_zhi_year": gan_zhi_year,
                    "zodiac": zodiac,
                    "solar_term": solar_term,
                    "suit": suit_list,
                    "taboo": taboo_list,
                    "message": text
                }
            }

    except Exception as e:
        return {"success": False, "error": f"计算错误: {str(e)}"}

def _calc_next_relative(data: dict) -> dict:
    """✅ 语义化相对时间计算核心逻辑"""
    base_dt = data.get("base_time")
    if base_dt is None:
        base_dt = datetime.now().replace(microsecond=0)
    elif isinstance(base_dt, date) and not isinstance(base_dt, datetime):
        base_dt = datetime.combine(base_dt, time(0, 0))
    elif isinstance(base_dt, str):
        try:
            # 🚀 支持 ISO 8601 字符串（UTC/时区/本地时间）
            # 示例： "2024-06-15T10:30:00Z"、"2024-06-15T10:30:00+08:00"、"2024-06-15"
            base_dt = isoparse(base_dt)
            # 处理纯日期字符串（如 "2024-06-15" → 00:00）
            if isinstance(base_dt, date) and not isinstance(base_dt, datetime):
                base_dt = datetime.combine(base_dt, time(0, 0))
            base_dt = base_dt.replace(microsecond=0)
        except ValueError:
            return {"success": False, "error": f"base_time 字符串格式无效：{data.get('base_time', 'unknown')}"}
    else:
        return {"success": False, "error": f"base_time 类型无效：{type(data.get('base_time')).__name__}"}
    # 提取并规范化时间字段（None 表示“不覆盖”）
    offset = data.get("offset", 0)
    unit = data.get("unit")
    weekday = data.get("weekday")
    day = data.get("day")
    month = data.get("month") 
    hour = data.get("hour")
    minute = data.get("minute")
    second = data.get("second")

    delta = relativedelta()

    if unit is None:
        target_dt = base_dt.replace(microsecond=0)
    else:
        if unit not in ["second", "minute", "hour", "day", "week", "month", "year"]:
            return {"success": False, "error": f"不支持的单位: {unit}"}
        if unit == "week" and weekday not in range(7):
            return {"success": False, "error": "unit='week' 时必须提供 weekday (0-6)"}
        if unit == "month":
            if day is None or not isinstance(day, int) or day < 1 or day > 31:
                return {"success": False, "error": "unit='month' 时必须提供 day (1-31)"}
        if unit == "year":
            if month is None or month not in range(1, 13):
                return {"success": False, "error": "unit='year' 时必须提供 month (1-12)"}
            if day is None or not isinstance(day, int) or day < 1 or day > 31:
                return {"success": False, "error": "unit='year' 时必须提供 day (1-31)"}

    # ✅ 只有当用户显式指定时间时才校验
    if any(x is not None for x in (hour, minute, second)):
        if hour is not None and not (0 <= hour <= 23):
            return {"success": False, "error": "hour 必须在 0-23 范围内"}
        if minute is not None and not (0 <= minute <= 59):
            return {"success": False, "error": "minute 必须在 0-59 范围内"}
        if second is not None and not (0 <= second <= 59):
            return {"success": False, "error": "second 必须在 0-59 范围内"}

    # 🛠️ 核心计算：使用 relativedelta 精准处理历法
    try:
        # Step 1: 计算日期偏移（核心逻辑）
        if unit == "hour":
            delta = relativedelta(hours=offset)
        elif unit == "minute":
            delta = relativedelta(minutes=offset)
        elif unit == "day":
            delta = relativedelta(days=offset)
        elif unit == "week":
            # 先移动 offset 周，再调整到目标 weekday
            delta = relativedelta(weeks=offset, weekday=weekday)
        elif unit == "month":
            # 先移动 offset 月，再调整到 day 日（自动处理月末）
            delta = relativedelta(months=offset, day=day)
        elif unit == "year":
            # 先移动 offset 年，再调整到 month 日
            delta = relativedelta(years=offset, month=month, day=day)
        
        # Step 2: 应用偏移（base_dt + delta）
        target_dt = base_dt + delta
        
        # Step 3: 覆盖时间（如果用户指定了时分秒）
        time_updates = {
            k: v for k, v in data.items() 
            if k in ["hour", "minute", "second"] and v is not None
        }

        if time_updates:
            target_dt = target_dt.replace(**time_updates)

        # ✅ 返回标准格式
        return {
            "success": True,
            "data": {
                "run_at": target_dt.isoformat(),
                "date": target_dt.strftime("%Y-%m-%d"),
                "time": target_dt.strftime("%H:%M:%S"),
                "weekday": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][target_dt.weekday()],
                "lunar": str(LunarDate.fromSolarDate(target_dt.year, target_dt.month, target_dt.day)),
                "message": f"{target_dt.strftime('%Y年%m月%d日 %H:%M:%S')}（星期{['一','二','三','四','五','六','日'][target_dt.weekday()]}）"
            }
        }
        
    except Exception as e:
        return {"success": False, "error": f"计算失败: {str(e)}"}

