"""
verify_encoding.py - 将非GBK编码的源文件转换为GBK+CRLF格式
支持 opencode.json 中 gbk-encoding-fix formatter 定义的所有扩展名。
声明为 UTF-8（或无声明）的 .ui/.qrc/.xml 保持原编码，避免破坏 XML 编码声明。
调用方式:
    python verify_encoding.py <path1> [path2 ...] [--dry-run] [--verbose]
"""

import os
import sys
import argparse
import re
from collections import OrderedDict

SOURCE_EXTENSIONS = {
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".cxx",
    ".hxx",
    ".cc",
    ".hh",
    ".ino",
    ".py",
    ".rc",
    ".def",
    ".json",
    ".jsonc",
    ".xml",
    ".props",
    ".targets",
    ".sln",
    ".vcxproj",
    ".filters",
    ".cfg",
    ".ini",
    ".md",
    ".txt",
    ".pro",
    ".pri",
    ".qrc",
    ".ui",
    ".cmake",
    ".yaml",
    ".yml",
    ".toml",
    ".bat",
    ".cmd",
    ".ps1",
    ".sh",
    ".css",
    ".js",
    ".ts",
    ".html",
    ".htm",
    ".natvis",
}

TARGET_ENCODING = "gbk"
TARGET_NEWLINE = "\r\n"
NEWLINE_BYTES = b"\r\n"

BOM_MAP = OrderedDict(
    [
        (b"\xef\xbb\xbf", "utf-8-sig"),
        (b"\xff\xfe", "utf-16-le"),
        (b"\xfe\xff", "utf-16-be"),
    ]
)

COMMON_ENCODINGS = [
    "gbk",
    "gb2312",
    "utf-8",
    "utf-16",
    "utf-16-le",
    "utf-16-be",
    "latin-1",
]

# XML 声明中的 encoding 属性，例如 <?xml version="1.0" encoding="UTF-8"?>
_XML_DECL_ENCODING_RE = re.compile(
    rb'<\?xml[^>]*?encoding\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE
)

GBK_FAMILY_ENCODINGS = ("gbk", "gb2312", "gb18030")

# XML 规范默认编码为 UTF-8；这些扩展名没有 XML 声明时也按 UTF-8 保护
XML_UTF8_DEFAULT_EXTENSIONS = (".ui", ".qrc", ".xml")


def _normalize_encoding_name(name):
    return name.strip().lower().replace("-", "").replace("_", "")


def declared_xml_encoding(raw):
    """返回 XML 声明中声明的编码名（小写），没有声明时返回 None。"""
    match = _XML_DECL_ENCODING_RE.search(raw[:1024])
    if not match:
        return None
    return match.group(1).decode("ascii", "ignore").strip().lower()


def detect_encoding(raw):
    for bom, enc in BOM_MAP.items():
        if raw.startswith(bom):
            return enc, bom

    for enc in ["gbk", "gb2312"]:
        try:
            raw.decode(enc)
            return enc, None
        except UnicodeDecodeError:
            pass

    try:
        raw.decode("utf-8")
        return "utf-8", None
    except UnicodeDecodeError:
        pass

    for enc in ["utf-16-le", "utf-16-be"]:
        try:
            raw.decode(enc)
            return enc, None
        except:
            pass

    try:
        raw.decode("latin-1")
        return "latin-1", None
    except:
        pass

    return "unknown", None


def is_source_file(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    return ext in SOURCE_EXTENSIONS


def normalize_newlines(content):
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    return content.replace("\n", "\r\n")


def has_crlf(raw):
    if NEWLINE_BYTES in raw:
        return True
    if b"\n" in raw and NEWLINE_BYTES not in raw:
        return False
    return True


def convert_file(filepath, dry_run=False):
    with open(filepath, "rb") as f:
        raw = f.read()

    if not raw:
        return "skip_empty", None

    # XML 文件（.ui/.qrc/.xml 等）的编码由 XML 声明决定（实际项目大多声明 UTF-8）。
    # 只有声明为 GBK 族的 XML 才允许走下面的 GBK+CRLF 规范化；其余情况保持原编码，
    # 避免把 UTF-8 声明文件写成 GBK 字节（"GBK 字节 + UTF-8 声明"会让解析失败）。
    ext = os.path.splitext(filepath)[1].lower()
    declared = declared_xml_encoding(raw)
    if declared is not None:
        if _normalize_encoding_name(declared) not in GBK_FAMILY_ENCODINGS:
            return "skip_preserved", None
    elif ext in XML_UTF8_DEFAULT_EXTENSIONS:
        # XML 默认编码是 UTF-8，无声明时也不能强制转成 GBK
        return "skip_preserved", None

    encoding, bom = detect_encoding(raw)
    is_gbk = encoding.lower() in ("gbk", "gb2312", "gb18030", "ascii")
    needs_crlf = not has_crlf(raw)

    if is_gbk and not needs_crlf:
        return "skip_ok", None

    if is_gbk and needs_crlf:
        if bom:
            raw_no_bom = raw[len(bom) :]
            try:
                content = raw_no_bom.decode("gbk")
            except:
                return "error_decode", "BOM stripped GBK decode failed"
        else:
            try:
                content = raw.decode("gbk")
            except:
                return "error_decode", "GBK decode failed for CRLF fix"

        new_content = normalize_newlines(content)
        if dry_run:
            return "dry_run_crlf", None

        try:
            with open(filepath, "w", encoding="gbk", newline="") as f:
                f.write(new_content)
            return "fixed_crlf", None
        except Exception as e:
            return "error_write", str(e)

    if bom:
        raw_payload = raw[len(bom) :]
    else:
        raw_payload = raw

    detect_enc = encoding
    try:
        content = raw_payload.decode(detect_enc)
    except (UnicodeDecodeError, LookupError):
        for fallback in ["gbk", "utf-8", "utf-16-le", "utf-16-be", "latin-1"]:
            if fallback == detect_enc:
                continue
            try:
                content = raw_payload.decode(fallback)
                detect_enc = fallback
                break
            except (UnicodeDecodeError, LookupError):
                continue
        else:
            return "error_decode", "Cannot decode with any known encoding"

    if detect_enc.lower() in ("gbk", "gb2312", "gb18030", "ascii"):
        new_content = normalize_newlines(content)
        if dry_run:
            return "dry_run", None
        try:
            with open(filepath, "w", encoding="gbk", newline="") as f:
                f.write(new_content)
            return "fixed_crlf", None
        except Exception as e:
            return "error_write", str(e)

    try:
        gbk_content = content.encode("gbk")
    except UnicodeEncodeError as e:
        return "error_encode", str(e)

    new_content = normalize_newlines(content)
    if dry_run:
        return "dry_run", None

    try:
        with open(filepath, "w", encoding="gbk", newline="") as f:
            f.write(new_content)
        return "converted", detect_enc
    except Exception as e:
        return "error_write", str(e)


def collect_files(paths):
    files = []
    for path in paths:
        if os.path.isfile(path):
            if is_source_file(path):
                files.append(path)
        elif os.path.isdir(path):
            for root, dirs, filenames in os.walk(path):
                dirs[:] = [
                    d
                    for d in dirs
                    if not d.startswith(".")
                    and d not in (".git", ".svn", "__pycache__", ".vs", "node_modules")
                ]
                for fname in filenames:
                    fpath = os.path.join(root, fname)
                    if is_source_file(fpath):
                        files.append(fpath)
        else:
            print("[WARN] Path not found: %s" % path)
    return sorted(set(files))


LABELS = {
    "skip_ok": "[OK]",
    "skip_preserved": "[PRESERVED]",
    "skip_empty": "[EMPTY]",
    "fixed_crlf": "[FIXED CRLF]",
    "converted": "[CONVERT]",
    "dry_run": "[DRY-RUN]",
    "dry_run_crlf": "[DRY-RUN CRLF]",
    "error_decode": "[ERROR DECODE]",
    "error_encode": "[ERROR ENCODE]",
    "error_write": "[ERROR WRITE]",
}


def main():
    parser = argparse.ArgumentParser(
        description="将非GBK编码的文件转换为GBK+CRLF格式，支持 .c/.cpp/.h/.hpp/.py/.json/.xml/.vcxproj/.yaml/.yml/.md/.txt/.bat/.ps1 等 40+ 种扩展名"
    )
    parser.add_argument("paths", nargs="+", help="要处理的文件或目录路径")
    parser.add_argument(
        "--dry-run", action="store_true", help="仅检测和报告，不实际修改文件"
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="显示所有文件的状态（默认仅显示有变更的文件）",
    )
    parser.add_argument(
        "--extensions",
        nargs="?",
        default=None,
        help='额外支持的文件扩展名，逗号分隔 (如 ".txt,.xml")',
    )
    args = parser.parse_args()

    global SOURCE_EXTENSIONS
    if args.extensions:
        for ext in args.extensions.split(","):
            ext = ext.strip()
            if ext and not ext.startswith("."):
                ext = "." + ext
            if ext:
                SOURCE_EXTENSIONS.add(ext)

    files = collect_files(args.paths)

    if not files:
        print("No source files found to process.")
        return 1

    print("Scanning %d file(s)..." % len(files))
    if args.dry_run:
        print("*** DRY RUN MODE - no files will be modified ***")
    print()

    stats = {
        "skip_ok": 0,
        "skip_preserved": 0,
        "skip_empty": 0,
        "fixed_crlf": 0,
        "converted": 0,
        "dry_run": 0,
        "dry_run_crlf": 0,
        "error_decode": 0,
        "error_encode": 0,
        "error_write": 0,
    }

    for fpath in files:
        relpath = fpath
        result, detail = convert_file(fpath, dry_run=args.dry_run)
        stats[result] = stats.get(result, 0) + 1

        if result.startswith("error"):
            print("%s %s  (%s)" % (LABELS.get(result, result), relpath, detail or ""))
        elif result in ("fixed_crlf", "converted", "dry_run", "dry_run_crlf"):
            if result == "converted":
                print("%s %s  %s -> GBK+CRLF" % (LABELS[result], relpath, detail))
            else:
                print("%s %s" % (LABELS[result], relpath))
        elif args.verbose:
            print("%s %s" % (LABELS.get(result, result), relpath))

    print()
    print("=" * 60)
    print("Summary:")
    print("  Already OK (GBK+CRLF):  %d" % stats["skip_ok"])
    print("  Preserved (XML encoding):%d" % stats["skip_preserved"])
    print("  CRLF fixed:              %d" % stats["fixed_crlf"])
    print("  Converted to GBK+CRLF:   %d" % stats["converted"])
    print("  Dry-run (would convert): %d" % (stats["dry_run"] + stats["dry_run_crlf"]))
    err_total = stats["error_decode"] + stats["error_encode"] + stats["error_write"]
    print("  Errors:                  %d" % err_total)
    print("  Empty files:             %d" % stats["skip_empty"])
    print("  Total:                   %d" % len(files))
    print("=" * 60)

    if err_total > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
