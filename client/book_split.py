#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import argparse
import hashlib
from pathlib import Path
from typing import List, Tuple, Dict


def _split_into_complete_sentences_simple(text: str) -> List[str]:
    """
    Minimal logic:
    - Use a stack to track nested quotes and parentheses
    - Only split at terminal punctuation (。！？) when the stack is empty (no unclosed quotes/parentheses)
    - Trim trailing closing symbols/whitespace after split (e.g., 。”” → merge into one sentence)
    """
    if not text:
        return []

    sentences = []
    i = 0
    n = len(text)
    
    quote_stack = []   # Only stores opening quotes: '“','‘','"','\''
    paren_stack = []   # Stores opening parentheses: '（','[','(','{'

    start = 0  # Start position of current sentence

    while i < n:
        c = text[i]

        # Maintain quote stack (only supports pairs)
        if c in "“‘\"'":
            quote_stack.append(c)
        elif c in "”’\"'":
            if quote_stack:
                # Check if matching (Chinese/English pairing)
                open_c = quote_stack[-1]
                if (open_c == '“' and c == '”') or (open_c == '‘' and c == '’') or \
                   (open_c in '"\'' and open_c == c):
                    quote_stack.pop()

        # Maintain parenthesis stack
        elif c in "（【［(":
            paren_stack.append(c)
        elif c in "）】］)":
            if paren_stack:
                open_c = paren_stack[-1]
                if (open_c == '（' and c == '）') or \
                   (open_c in '([{' and c in ')]}'):
                    paren_stack.pop()

        # 🔑 Key: Sentence terminal punctuation detection (only when no nesting)
        elif c in "。！？":
            # Only split if no nested quotes/parentheses
            if not quote_stack and not paren_stack:
                # Trim trailing closing symbols/whitespace/punctuation (e.g., 。””！ )
                j = i + 1
                while j < n and text[j] in "”’\"'，,;；:： \n\t":
                    j += 1
                # Collect sentence
                sentence = text[start:j].strip()
                if sentence:
                    sentences.append(sentence)
                start = j
                i = j - 1  # Step back (outer i++ will advance to j)
        i += 1

    # Handle trailing incomplete sentence (no terminal punctuation)
    if start < n:
        tail = text[start:].strip()
        if tail:
            sentences.append(tail)

    return sentences

def _split_into_paragraphs_by_length(
    text: str,
    max_chars: int = 400,
    min_chars: int = 80
) -> List[str]:
    """
    Split text into paragraphs by target length:
    - Attempt splits only at sentence terminal punctuation (。！？) or line breaks
    - Trim trailing punctuation/whitespace after split (e.g., '。" ')
    - Paragraph length ≤ max_chars (priority), but ≥ min_chars (prevent over-fragmentation)
    """
    if not text:
        return []

    paragraphs = []
    start = 0
    n = len(text)
    
    # Helper: check if character is sentence terminal punctuation (supports Chinese/English)
    def is_sentence_end(c):
        return c in "。！？!? "

    # Helper: skip trailing punctuation/whitespace
    def skip_trailing_punct(text, i):
        while i < len(text) and text[i] in "”’\"'，,;；:： \n\t\r！？!?。、·…":
            i += 1
        return i

    i = 0
    last_cut = 0  # Last split position (avoid infinite loop)

    while i < n:
        # Accumulate from start, find first position ≥ max_chars located at sentence terminal punctuation
        j = start
        # Quick skip: if current segment exceeds max_chars, must split
        if i - start >= max_chars:
            # Backtrack from i to find the nearest sentence terminal punctuation
            found_cut = False
            # Search within max_chars range backwards (e.g., start=0, i=700 → check [start, i-1])
            for k in range(min(i - 1, start + max_chars - 1), start - 1, -1):
                if is_sentence_end(text[k]):
                    # Try trimming trailing punctuation/whitespace
                    cut_pos = skip_trailing_punct(text, k + 1)
                    sentence = text[start:cut_pos].strip()
                    if sentence and len(sentence) >= min_chars:
                        paragraphs.append(sentence)
                        start = cut_pos
                        i = cut_pos
                        found_cut = True
                        break
            
            # If backtracking fails (e.g., single sentence too long), force split at max_chars (even if mid-sentence)
            if not found_cut:
                # Force truncation: take [start, start+max_chars), then skip whitespace
                cut_pos = skip_trailing_punct(text, start + max_chars)
                segment = text[start:cut_pos].strip()
                if segment:
                    paragraphs.append(segment)
                    start = cut_pos
                    i = cut_pos
        else:
            # Not yet exceeding length; continue scanning for sentence terminal punctuation
            if is_sentence_end(text[i]):
                cut_pos = skip_trailing_punct(text, i + 1)
                # If current segment ≥ min_chars → split; else continue accumulating (prevent fragmentation)
                if cut_pos - start >= min_chars:
                    sentence = text[start:cut_pos].strip()
                    if sentence:
                        paragraphs.append(sentence)
                        start = cut_pos
                        i = cut_pos
                # Otherwise continue accumulating (no split)
            i += 1

        # Safety exit: prevent infinite loop (when i stalls)
        if i <= last_cut:
            i = last_cut + 1
        last_cut = i

    # Handle tail
    if start < n:
        tail = text[start:].strip()
        if tail:
            # If tail too short and previous paragraphs exist, try merging (prevent trailing short paragraph)
            if len(tail) < min_chars and paragraphs:
                paragraphs[-1] += tail
            else:
                paragraphs.append(tail)

    # Cleanup: merge short segments (secondary protection)
    final = []
    for p in paragraphs:
        if final and len(p) < min_chars:
            final[-1] += p
        else:
            final.append(p)
    
    return final
