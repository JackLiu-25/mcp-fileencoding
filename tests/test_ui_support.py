import asyncio
import json

import pytest

import verify_encoding
from encoding_store import clear_all
from server import handle_read_file, handle_write_file, handle_edit_file


_UTF8_UI = (
    '<?xml version="1.0" encoding="UTF-8"?>\r\n'
    '<ui version="4.0">\r\n'
    '  <class>DlgTest</class>\r\n'
    '  <widget class="QDialog" name="DlgTest">\r\n'
    '    <property name="windowTitle">\r\n'
    '      <string>测试窗口中文标题</string>\r\n'
    '    </property>\r\n'
    '  </widget>\r\n'
    '</ui>\r\n'
)

_GBK_UI = _UTF8_UI.replace('encoding="UTF-8"', 'encoding="GBK"')

_UTF8_QRC = (
    '<RCC>\r\n'
    '  <qresource prefix="/">\r\n'
    '    <file>图标/保存.png</file>\r\n'
    '  </qresource>\r\n'
    '</RCC>\r\n'
)


@pytest.fixture(autouse=True)
def clean_store() -> None:
    clear_all()


def _parse(result) -> dict:
    return json.loads(result[0].text)


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _read_ui(tmp_path: pytest.TempPathFactory, name: str, text: str, encoding: str):
    file = tmp_path / name  # type: ignore[operator]
    file.write_bytes(text.encode(encoding))  # type: ignore[union-attr]
    result = _parse(run(handle_read_file({"path": str(file)})))
    assert result["success"] is True
    return file, result


class TestUiReadWrite:
    def test_read_utf8_ui(self, tmp_path: pytest.TempPathFactory) -> None:
        _file, result = _read_ui(tmp_path, "utf8_form.ui", _UTF8_UI, "utf-8")
        assert result["encoding"] == "utf-8"
        assert "测试窗口中文标题" in result["content"]

    def test_read_gbk_ui(self, tmp_path: pytest.TempPathFactory) -> None:
        _file, result = _read_ui(tmp_path, "gbk_form.ui", _GBK_UI, "gbk")
        assert result["encoding"] in ("gbk", "gb18030")
        assert "测试窗口中文标题" in result["content"]

    def test_edit_utf8_ui_keeps_utf8(self, tmp_path: pytest.TempPathFactory) -> None:
        file, _ = _read_ui(tmp_path, "utf8_form.ui", _UTF8_UI, "utf-8")
        result = _parse(run(handle_edit_file({
            "path": str(file),
            "old_string": "测试窗口中文标题",
            "new_string": "测试窗口新标题",
        })))
        assert result["success"] is True
        text = file.read_bytes().decode("utf-8")  # type: ignore[union-attr]
        assert 'encoding="UTF-8"' in text
        assert "测试窗口新标题" in text
        assert "测试窗口中文标题" not in text

    def test_edit_gbk_ui_keeps_gbk(self, tmp_path: pytest.TempPathFactory) -> None:
        file, _ = _read_ui(tmp_path, "gbk_form.ui", _GBK_UI, "gbk")
        result = _parse(run(handle_edit_file({
            "path": str(file),
            "old_string": "测试窗口中文标题",
            "new_string": "测试窗口新标题",
        })))
        assert result["success"] is True
        raw = file.read_bytes()  # type: ignore[union-attr]
        with pytest.raises(UnicodeDecodeError):
            raw.decode("utf-8")
        assert "测试窗口新标题".encode("gbk") in raw

    def test_write_utf8_ui_keeps_utf8(self, tmp_path: pytest.TempPathFactory) -> None:
        file = tmp_path / "new_form.ui"  # type: ignore[operator]
        result = _parse(run(handle_write_file({
            "path": str(file),
            "content": _UTF8_UI,
            "encoding": "utf-8",
        })))
        assert result["success"] is True
        assert 'encoding="UTF-8"' in file.read_bytes().decode("utf-8")  # type: ignore[union-attr]


class TestVerifyEncodingUi:
    def test_declared_utf8_ui_is_left_untouched(self, tmp_path: pytest.TempPathFactory) -> None:
        file = tmp_path / "form.ui"  # type: ignore[operator]
        file.write_bytes(_UTF8_UI.encode("utf-8"))  # type: ignore[union-attr]
        before = file.read_bytes()  # type: ignore[union-attr]
        result, _detail = verify_encoding.convert_file(str(file))
        assert result == "skip_preserved"
        assert file.read_bytes() == before  # type: ignore[union-attr]

    def test_undeclared_utf8_qrc_is_preserved(self, tmp_path: pytest.TempPathFactory) -> None:
        file = tmp_path / "resource.qrc"  # type: ignore[operator]
        file.write_bytes(_UTF8_QRC.encode("utf-8"))  # type: ignore[union-attr]
        before = file.read_bytes()  # type: ignore[union-attr]
        result, _detail = verify_encoding.convert_file(str(file))
        assert result == "skip_preserved"
        assert file.read_bytes() == before  # type: ignore[union-attr]

    def test_declared_utf8_xml_is_preserved(self, tmp_path: pytest.TempPathFactory) -> None:
        file = tmp_path / "data.xml"  # type: ignore[operator]
        file.write_bytes(
            b'<?xml version="1.0" encoding="utf-8"?>\r\n<root>\xe4\xb8\xad\xe6\x96\x87</root>\r\n'
        )
        before = file.read_bytes()  # type: ignore[union-attr]
        result, _detail = verify_encoding.convert_file(str(file))
        assert result == "skip_preserved"
        assert file.read_bytes() == before  # type: ignore[union-attr]

    def test_declared_gbk_ui_can_still_be_normalized(self, tmp_path: pytest.TempPathFactory) -> None:
        file = tmp_path / "form_gbk.ui"  # type: ignore[operator]
        # 仅 LF 的 GBK .ui：声明为 GBK，允许规范化为 CRLF
        file.write_bytes(_GBK_UI.replace("\r\n", "\n").encode("gbk"))  # type: ignore[union-attr]
        result, _detail = verify_encoding.convert_file(str(file))
        assert result == "fixed_crlf"
        raw = file.read_bytes()  # type: ignore[union-attr]
        assert b"\r\n" in raw
        assert "测试窗口中文标题".encode("gbk") in raw
