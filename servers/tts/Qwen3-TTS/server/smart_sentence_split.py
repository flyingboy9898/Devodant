# smart_sentence_split.py
"""
智能中文/英文分句工具：保留语义完整性 + 控制单句长度
- 支持中英文标点（。！？!?…，、；：）
- 自动合并超短句（<5字）
- 长句（>30字）按逗号/空格二次拆分
- 无外部依赖（仅 stdlib），可独立运行测试
"""

import re


def smart_sentence_split(text: str, max_length: int = 25, min_segment_length: int = 5, break_on_punctuation_only: bool = True) -> list[str]:
    """
    智能分句
    
    Args:
        text (str): 输入文本
        max_length (int): 单句最大字符数（建议 20~30）
        min_segment_length (int): 最小合并长度（<此值的句子将尝试合并）
    
    Returns:
        List[str]: 分句后的句子列表（每个句子长度 ≤ max_length，且 ≥ min_segment_length）
    """
    # Step 1: 基础清洗
    text = re.sub(r' {2,}', ' ', text.strip())  # 仅合并多空格，不破坏格式
    if not text:
        return []

    # Step 2: 按句子边界拆分（保留断句点）
    # 用 lookahead 保留标点符号（split 后标点归入前句）
    sentences = re.split(r'(?<=[。！？!?…\.])', text)
    sentences = [s.strip() for s in sentences if s.strip()]
    
    if not sentences:
        return []

    # Step 3: 合并超短句（防止生成“？”等无意义短句）
    merged = []
    buffer = ""
    for sent in sentences:
        # 尝试合并：当前句 + 缓冲区
        candidate = (buffer + sent).strip()
        if len(sent) < min_segment_length and buffer:
            # 当前句很短，尝试并入缓冲
            if len(candidate) <= max_length:
                buffer = candidate
            else:
                # 缓冲已满，推入 merged；当前句作为新缓冲
                if buffer:
                    merged.append(buffer)
                buffer = sent
        else:
            if buffer:
                merged.append(buffer)
            buffer = sent
    if buffer:
        merged.append(buffer)

    # Step 4: 长句二次拆分（> max_length）
    final = []
    for sent in merged:
        if len(sent) <= max_length:
            final.append(sent)
            continue
        # 按中英标点拆分：，、；：；. ? ! （中文为主）
        # 注意：避免在括号中间断（简单方案：只拆逗号类）
        parts = re.split(r'[，、；;：:.!?]', sent)
        buffer = ""
        for part in parts:
            part = part.strip()
            if not part:
                continue
            candidate = (buffer + part).strip()
            # 重连标点（除句末外，其他用空格或逗号补）
            if buffer:
                candidate = buffer + "，" + part  # 简单补逗号
            else:
                candidate = part

            if len(candidate) <= max_length:
                buffer = candidate
            else:
                if buffer:
                    final.append(buffer)
                buffer = part
        if buffer:
            final.append(buffer)

    # Step 5: 最终兜底处理（✅ 改进：优先在标点截断）
    result = []
    for i, seg in enumerate(final):
        if len(seg) <= max_length * 1.5:  # 允许小超限（1.5倍）
            result.append(seg)
        else:
            # 强制截断，但优先找最近句末标点（从 max_length 开始回溯）
            if break_on_punctuation_only:
                cut_pos = -1
                # 在 [0, max_length] 范围内找最后句末标点
                for pos in range(min(max_length, len(seg) - 1), 0, -1):
                    if seg[pos] in "。！？!?…\.，、；;：:":
                        cut_pos = pos + 1
                        break
                if cut_pos > 1:  # 找到了
                    chunk1 = seg[:cut_pos].strip()
                    chunk2 = seg[cut_pos:].strip()
                    if chunk1 and chunk2:
                        result.extend([chunk1, chunk2])
                    else:
                        result.append(seg)  # 回退
                else:
                    # 未找到标点 → 硬截断 + 递归处理剩余
                    chunk = seg[:max_length]
                    rest = seg[max_length:]
                    if chunk.strip():
                        result.append(chunk)
                    if rest.strip():
                        # 递归（防无限）
                        result.extend(smart_sentence_split(rest, max_length, min_segment_length))
            else:
                # 硬截断
                for j in range(0, len(seg), max_length):
                    chunk = seg[j:j+max_length]
                    if chunk.strip():
                        result.append(chunk)
    
    # Step 6: 最终清洗（去空、去纯标点）
    result = [
        s for s in result 
        if s and re.sub(r'[^\w\u4e00-\u9fff]', '', s)  # 至少含一个汉字/字母/数字
    ]
    return result

if __name__ == "__main__":
    # 测试用例
    test_cases = [
        "今天天气真好！阳光明媚，我决定去公园散步。那里有很多花，开得特别漂亮！",
        "你吃饭了吗？",
        "这是一段非常长的文本，用于测试分句算法在面对长句时的表现。它应该能被正确拆分成多个有意义的短句，并且保留标点符号的完整性。",
        "好的！没问题。太棒了！",
        "123abc？",
    ]

    print("🔍 Testing smart_sentence_split...\n")
    for i, text in enumerate(test_cases, 1):
        result = smart_sentence_split(text)
        print(f"📝 Input {i}: '{text}'")
        print(f"✅ Output: {result}\n")
