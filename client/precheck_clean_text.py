# precheck_text.py —— Text Pre-check and Cleaning

import re
from typing import Tuple, List


NULL_CHAR = '\x00'
# Illegal characters: control characters (all C0/C1 except \t \n \r)
ILLEGAL_CHARS = re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F]')
# Characters to replace with space (to avoid concatenation):
REPLACE_WITH_SPACE = {'\u200B', '\u200C', '\u200D', '\uFEFF'}
# Optional: whether to remove all Unicode control characters (use with caution! may affect layout)
REMOVE_ALL_CONTROL_CHARS = False


def detect_and_clean_text(text: str) -> Tuple[str, List[str]]:
    """
    ✅ Detect and clean illegal characters in text
    Returns: (cleaned_text, issues) 
    - cleaned_text: cleaned text (safe for storage)
    - issues: [list of issue descriptions], empty if no issues
    """
    issues = []
    original_len = len(text)
    if not text:
        return text, ["Text is empty"]

    # Step 1: Detect NULL characters (most hazardous!)
    null_count = text.count(NULL_CHAR)
    if null_count > 0:
        issues.append(f"⚠️ Found {null_count} NULL characters (\\x00)")
        # # Replace with full-width space (or half-width, per requirement); full-width is more visible
        text = text.replace(NULL_CHAR, '\u3000')  # full-width space

    # Step 2: Remove other illegal control characters (except newline/carriage return/tab)
    # Preserving \n \r \t maintains paragraph structure (especially important for Chinese text segmentation)
    if REMOVE_ALL_CONTROL_CHARS:
        # Safe cleaning: retain only common layout control characters
        text = re.sub(r'[\x00-\x1F\x7F-\x9F]', '', text)
        cleaned_count = original_len - len(text)
        if cleaned_count > 0:
            issues.append(f"ℹ️ Removed {cleaned_count} illegal control characters")
    else:
        # Precise cleaning: remove only control characters excluding newline/carriage return/tab
        def clean_ctrl(m):
            c = m.group(0)
            if c in '\n\r\t':
                return c  # preserve
            return ''  # delete
        new_text = re.sub(r'[\x00-\x1F\x7F-\x9F]', clean_ctrl, text)
        if new_text != text:
            issues.append(f"ℹ️ Removed illegal control characters (newline/carriage return/tab preserved)")
        text = new_text

    # Step 3: Remove zero-width/format interference characters
    for char in REPLACE_WITH_SPACE:
        if char in text:
            issues.append(f"ℹ️ Found zero-width character '{repr(char)}', replaced with space")
            text = text.replace(char, ' ')

    # Step 4: Check if cleaned text is empty or whitespace-only
    if not text.strip():
        issues.append("❌ Text is empty after cleaning (originally contained only illegal characters)")

    # Step 5: Optional: check text length (prevent excessive length)
    if len(text) > 10_000_000:  # 10MB limit (adjustable)
        issues.append(f"⚠️ Text too long ({len(text)} chars); consider splitting")

    return text, issues

