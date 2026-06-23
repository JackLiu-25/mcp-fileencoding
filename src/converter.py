"""
编码转换模块
"""

from pathlib import Path


def decode_to_utf8(data: bytes, encoding: str) -> tuple[str, list[str]]:
    """
    将字节数据从指定编码转换为 UTF-8 字符串
    返回 (内容, 警告列表)
    """
    warnings: list[str] = []

    # 处理带 BOM 的 UTF-8
    if encoding.lower() in ('utf-8-sig', 'utf-8'):
        raw = data[3:] if data.startswith(b'\xef\xbb\xbf') else data
        try:
            return raw.decode('utf-8'), warnings
        except UnicodeDecodeError:
            warnings.append("部分字符无法用 UTF-8 解码，已替换为占位符")
            return raw.decode('utf-8', errors='replace'), warnings

    # 使用指定编码解码
    try:
        return data.decode(encoding), warnings
    except UnicodeDecodeError:
        warnings.append(f"部分字符无法用 {encoding} 解码，已替换为占位符")
        return data.decode(encoding, errors='replace'), warnings


def encode_from_utf8(content: str, encoding: str) -> tuple[bytes, list[str]]:
    """
    将 UTF-8 字符串转换为指定编码的字节数据
    返回 (字节数据, 警告列表)
    """
    warnings: list[str] = []

    # UTF-8 with BOM - 写回时恢复 BOM
    if encoding.lower() == 'utf-8-sig':
        return b'\xef\xbb\xbf' + content.encode('utf-8'), warnings

    if encoding.lower() == 'utf-8':
        return content.encode('utf-8'), warnings

    try:
        return content.encode(encoding), warnings
    except UnicodeEncodeError:
        warnings.append(f"部分字符无法用 {encoding} 编码，已替换为占位符")
        return content.encode(encoding, errors='replace'), warnings


def read_file_as_utf8(file_path: str | Path, encoding: str) -> tuple[str, list[str]]:
    """
    读取文件并转换为 UTF-8
    返回 (内容, 警告列表)
    """
    path = Path(file_path)
    with open(path, 'rb') as f:
        data = f.read()
    return decode_to_utf8(data, encoding)


# 需要 CRLF 换行符的源文件扩展名（Windows 平台 + VS2015 编译器要求）
_CRLF_EXTENSIONS = {'.h', '.cpp', '.rc', '.py'}


def _detect_line_ending(file_path: Path) -> str | None:
    """Detect existing line ending style. Returns '\r\n', '\n', or None.
    Also handles UTF-16 LE/BE files where newline is 2-byte encoded."""
    try:
        with open(file_path, 'rb') as f:
            chunk = f.read(4096)
        # Check for ASCII CRLF first
        if b'\r\n' in chunk:
            return '\r\n'
        # Check for UTF-16 LE CRLF (0d 00 0a 00)
        if b'\x0d\x00\x0a\x00' in chunk:
            return '\r\n'
        # Check for UTF-16 BE CRLF (00 0d 00 0a)
        if b'\x00\x0d\x00\x0a' in chunk:
            return '\r\n'
        # Check for bare LF (ASCII or UTF-16)
        if b'\n' in chunk or b'\x0a\x00' in chunk or b'\x00\x0a' in chunk:
            return '\n'
    except (OSError, FileNotFoundError):
        pass
    return None


def write_file_from_utf8(file_path: str | Path, content: str, encoding: str) -> list[str]:
    """Write UTF-8 content to file, converting to target encoding.

    Line ending rules (applied by both edit_file_with_encoding and write_file_with_encoding):
    1. Modifying existing file -> preserve original line endings (CRLF or LF)
    2. Creating new .h/.cpp/.rc/.py source file -> default to CRLF
    3. Creating other new files -> keep content's original line endings
    """
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        # 修改已有文件：保留原始换行符风格
        original_le = _detect_line_ending(path)
        if original_le == '\r\n':
            content = content.replace('\r\n', '\n').replace('\n', '\r\n')
        elif original_le == '\n':
            content = content.replace('\r\n', '\n')
        # 检测不到（空文件等），不做转换
    elif path.suffix.lower() in _CRLF_EXTENSIONS:
        # 新建源文件：默认 CRLF
        content = content.replace('\r\n', '\n').replace('\n', '\r\n')

    data, warnings = encode_from_utf8(content, encoding)
    with open(path, 'wb') as f:
        f.write(data)
    return warnings


def is_encoding_supported(encoding: str) -> bool:
    """检查编码是否被 Python 支持"""
    try:
        ''.encode(encoding)
        return True
    except LookupError:
        return False
