"""文档文本提取的轻量回归测试，不需要数据库或模型服务。

运行：python -m unittest knowledge.test_document_services
"""
import io
import unittest

from knowledge.services.documents import _extract_kp_names, _parse_txt


class DocumentServiceTests(unittest.TestCase):
    def test_txt_preserves_utf8_and_gbk_course_content(self):
        text = "关系模型：二维表\n主键：唯一标识一条记录"
        for encoding in ("utf-8", "gbk"):
            with self.subTest(encoding=encoding):
                self.assertEqual(_parse_txt(io.BytesIO(text.encode(encoding))), text)

    def test_empty_document_has_no_suggestions(self):
        self.assertEqual(_parse_txt(io.BytesIO(b"")), "")
        self.assertEqual(_extract_kp_names("\n  \n"), [])

    def test_suggestions_deduplicate_and_keep_first_source(self):
        suggestions = _extract_kp_names(
            "1. 关系模型\n关系模型：二维表\nSQL：结构化查询语言"
        )
        self.assertEqual([item["name"] for item in suggestions], ["关系模型", "SQL"])
        self.assertEqual(suggestions[0]["source_line"], "1. 关系模型")

    def test_suggestions_are_limited_to_ten_in_source_order(self):
        text = "\n".join(f"知识点{i}：说明" for i in range(15))
        self.assertEqual(
            [item["name"] for item in _extract_kp_names(text)],
            [f"知识点{i}" for i in range(10)],
        )


if __name__ == "__main__":
    unittest.main()
