"""Shared lexical hygiene for observable repository source syntax.

The helpers in this module are deliberately backend-neutral. They remove quoted
text and comments without changing source geometry, allowing structural,
relational and projection code to agree about which characters are executable
source rather than prose.
"""

from __future__ import annotations

import io
import re
import token
import tokenize


_C_LIKE_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_LEXICALLY_SUPPORTED_LANGUAGES = frozenset(
    {"python", "javascript", "typescript", "java"}
)


def extract_lexical_code_identifiers(
    language: str | None,
    content: str,
) -> tuple[str, ...] | None:
    """Return code tokens for supported languages, or ``None`` for fallback.

    Returning ``None`` is distinct from returning an empty tuple: callers retain
    their compatibility behavior for languages where this module cannot reliably
    distinguish source syntax from free text.
    """

    if language not in _LEXICALLY_SUPPORTED_LANGUAGES:
        return None
    if language == "python":
        return _python_identifiers(content)
    masked = mask_c_like_non_code(content)
    return tuple(match.group(0) for match in _C_LIKE_IDENTIFIER.finditer(masked))


def mask_c_like_non_code(content: str) -> str:
    """Mask comments and quoted literals while preserving line/column geometry.

    Single- and double-quoted literals are masked completely. Java text blocks are
    treated as one literal. For JavaScript templates, textual portions are masked
    while ``${...}`` expressions remain code, including nested templates.
    Unterminated literals/comments remain masked to EOF.
    """

    result = list(content)
    index = 0
    state = "code"
    delimiter = ""
    template_expressions: list[int] = []
    template_openers: list[int] = []
    previous_code_index: int | None = None
    while index < len(content):
        current = content[index]
        following = content[index + 1] if index + 1 < len(content) else ""

        if state == "code":
            if current == "/" and following == "/":
                _mask_range(result, index, index + 2)
                index += 2
                state = "line-comment"
                continue
            if current == "/" and following == "*":
                _mask_range(result, index, index + 2)
                index += 2
                state = "block-comment"
                continue
            if current == "/" and _starts_regex_literal(
                content,
                index,
                previous_code_index,
            ):
                result[index] = "0"
                previous_code_index = index
                index += 1
                state = "regex"
                delimiter = ""
                continue
            if content.startswith('"""', index):
                delimiter = '"""'
                _mask_range(result, index, index + 3)
                result[index] = "0"
                previous_code_index = index
                index += 3
                state = "string"
                continue
            if current in {"'", '"', "`"}:
                if current == "`":
                    result[index] = "0"
                    template_openers.append(index)
                    previous_code_index = index
                    index += 1
                    state = "template-text"
                    continue
                delimiter = current
                result[index] = "0"
                previous_code_index = index
                index += 1
                state = "string"
                continue
            if template_expressions and current == "{":
                template_expressions[-1] += 1
                previous_code_index = index
                index += 1
                continue
            if template_expressions and current == "}":
                if template_expressions[-1] == 0:
                    template_expressions.pop()
                    previous_code_index = index
                    index += 1
                    state = "template-text"
                    continue
                template_expressions[-1] -= 1
                previous_code_index = index
                index += 1
                continue
            if not current.isspace():
                previous_code_index = index
            index += 1
            continue

        if state == "line-comment":
            if current == "\n":
                state = "code"
            else:
                result[index] = " "
            index += 1
            continue

        if state == "block-comment":
            if current == "*" and following == "/":
                _mask_range(result, index, index + 2)
                index += 2
                state = "code"
                continue
            if current != "\n":
                result[index] = " "
            index += 1
            continue

        if state == "template-text":
            if current == "\\":
                result[index] = " "
                if index + 1 < len(content):
                    if content[index + 1] != "\n":
                        result[index + 1] = " "
                    index += 2
                else:
                    index += 1
                continue
            if current == "`":
                result[index] = " "
                previous_code_index = template_openers.pop()
                index += 1
                state = "code"
                continue
            if current == "$" and following == "{":
                template_expressions.append(0)
                result[index] = " "
                previous_code_index = None
                index += 2
                state = "code"
                continue
            if current != "\n":
                result[index] = " "
            index += 1
            continue

        if state == "regex":
            if current == "\\":
                result[index] = " "
                if index + 1 < len(content):
                    if content[index + 1] != "\n":
                        result[index + 1] = " "
                    index += 2
                else:
                    index += 1
                continue
            if current == "[":
                delimiter = "character-class"
                result[index] = " "
                index += 1
                continue
            if current == "]" and delimiter == "character-class":
                delimiter = ""
                result[index] = " "
                index += 1
                continue
            if current == "/" and not delimiter:
                result[index] = " "
                index += 1
                while index < len(content) and content[index].isalpha():
                    result[index] = " "
                    index += 1
                state = "code"
                continue
            if current == "\n":
                state = "code"
            else:
                result[index] = " "
            index += 1
            continue

        if current == "\\":
            result[index] = " "
            if index + 1 < len(content):
                if content[index + 1] != "\n":
                    result[index + 1] = " "
                index += 2
            else:
                index += 1
            continue
        if content.startswith(delimiter, index):
            _mask_range(result, index, index + len(delimiter))
            index += len(delimiter)
            state = "code"
            continue
        if current != "\n":
            result[index] = " "
        index += 1

    return "".join(result)


def _python_identifiers(content: str) -> tuple[str, ...]:
    values: list[str] = []
    stream = tokenize.generate_tokens(io.StringIO(content).readline)
    try:
        for observed in stream:
            if observed.type == token.NAME:
                values.append(observed.string)
    except (IndentationError, tokenize.TokenError):
        # Repository chunks may begin or end inside a larger construct. Tokens
        # emitted before incomplete trailing syntax remain directly observable.
        pass
    return tuple(values)


def _mask_range(values: list[str], start: int, end: int) -> None:
    for index in range(start, min(end, len(values))):
        if values[index] != "\n":
            values[index] = " "


def _starts_regex_literal(
    content: str,
    index: int,
    previous_code_index: int | None,
) -> bool:
    following = content[index + 1] if index + 1 < len(content) else ""
    if following in {"", "=", "/", "*"}:
        return False
    if previous_code_index is None:
        return True
    cursor = previous_code_index
    previous = content[cursor]
    if previous in "=([{!?:;,<>+-*%&|^~":
        return True
    if previous.isalnum() or previous in {"_", "$"}:
        end = cursor + 1
        while cursor >= 0 and (content[cursor].isalnum() or content[cursor] in {"_", "$"}):
            cursor -= 1
        return content[cursor + 1 : end] in {
            "await",
            "case",
            "delete",
            "do",
            "else",
            "in",
            "instanceof",
            "of",
            "return",
            "throw",
            "typeof",
            "void",
            "yield",
        }
    return False
