"""自动化测试：覆盖文本预处理、知识融合、文档解析、幻灯片渲染、错题去重、视频卡死清理。

运行：python manage.py test knowledge
"""
import io
import os
import tempfile

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from knowledge.text_process import (
    clean_text, split_sections, normalize_kp_name, canonical_kp_name,
)
from knowledge.slide_render import render_slide, _wrap_text
from knowledge.views import (
    _parse_txt, _extract_kp_names, _save_wrong_question, _sweep_stale_videos,
    _RELATION_TYPES,
)
from knowledge.models import GeneratedVideo


# ---------- 文本预处理：章节分割 / 段落清洗 / 名称归一 ----------
class TextProcessTests(SimpleTestCase):
    def test_clean_text_normalizes_newlines_and_collapses_blanks(self):
        raw = "第一段\r\n\r\n\r\n第二段\n   \n第三段"
        out = clean_text(raw)
        self.assertNotIn("\r", out)
        # 三个连续空行折叠为一个空行（不再有 \n\n\n）
        self.assertNotIn("\n\n\n", out)
        # 三个段落之间各保留一个空行
        self.assertEqual(out, "第一段\n\n第二段\n\n第三段")

    def test_split_sections_detects_chapter_headings(self):
        text = (
            "第1章 计算机系统概论\n本章介绍基本概念。\n"
            "1.1 冯诺依曼结构\n存储程序思想。\n"
            "第2章 数据的表示\n二进制与补码。\n"
        )
        sections = split_sections(text)
        titles = [s["title"] for s in sections]
        self.assertIn("第1章 计算机系统概论", titles)
        self.assertIn("第2章 数据的表示", titles)
        self.assertGreaterEqual(len(sections), 2)

    def test_split_sections_fallback_single_section(self):
        text = "这是一段没有任何标题的纯文本内容。\n第二行。"
        sections = split_sections(text)
        self.assertEqual(len(sections), 1)
        self.assertIn("纯文本", sections[0]["content"])

    def test_normalize_kp_name_fullwidth_and_lower(self):
        self.assertEqual(normalize_kp_name("　ＰＲＩＭＡＲＹ Key　"), "primary key")

    def test_canonical_kp_name_alias_mapping(self):
        self.assertEqual(canonical_kp_name("主码"), "主键")
        self.assertEqual(canonical_kp_name("数据库管理系统"), "dbms")
        self.assertEqual(canonical_kp_name("中央处理器"), "cpu")


# ---------- 文档解析 ----------
class ParseTests(SimpleTestCase):
    def test_parse_txt_utf8(self):
        data = "知识点：指令周期".encode("utf-8")
        self.assertIn("指令周期", _parse_txt(io.BytesIO(data)))

    def test_parse_txt_gbk(self):
        data = "知识点：主存储器".encode("gbk")
        self.assertIn("主存储器", _parse_txt(io.BytesIO(data)))

    def test_extract_kp_names_from_colon_lines(self):
        text = "关系模型：二维表\nSQL：结构化查询语言"
        names = [s["name"] for s in _extract_kp_names(text)]
        self.assertIn("关系模型", names)
        self.assertIn("SQL", names)


# ---------- 幻灯片渲染 ----------
class SlideRenderTests(SimpleTestCase):
    def test_render_slide_is_16_9(self):
        tmp = tempfile.mkdtemp()
        out = render_slide("标题：指令周期", ["取指令", "译码", "执行"], "讲解", out_dir=tmp)
        self.assertTrue(os.path.exists(out))
        from PIL import Image
        with Image.open(out) as im:
            self.assertEqual(im.size, (1280, 720))
        os.remove(out)

    def test_wrap_text_wraps_long_line(self):
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (100, 100))
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
        lines = _wrap_text(draw, "a" * 60, font, 60)
        self.assertGreater(len(lines), 1)


# ---------- 错题去重 / 视频卡死清理（需要数据库） ----------
class DedupAndSweepTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="x")

    def test_wrong_question_dedup_by_stem(self):
        from knowledge.models import WrongQuestion
        q1 = _save_wrong_question(self.user, "c1", "主键", "practice", None,
                                  "single", "什么是主键？", [], "A", "B")
        q2 = _save_wrong_question(self.user, "c1", "主键", "practice", None,
                                  "single", "什么是主键？", [], "A", "B")
        self.assertIsNotNone(q1)
        self.assertIsNone(q2)  # 同题干去重，第二次不写入
        self.assertEqual(WrongQuestion.objects.filter(user=self.user).count(), 1)

    def test_sweep_stale_videos_marks_error(self):
        from datetime import timedelta
        v = GeneratedVideo.objects.create(user=self.user, kind="student", status="generating")
        old = timezone.now() - timedelta(minutes=60)
        GeneratedVideo.objects.filter(id=v.id).update(created_at=old)
        _sweep_stale_videos()
        v.refresh_from_db()
        self.assertEqual(v.status, "error")

    def test_relation_type_whitelist(self):
        self.assertEqual(_RELATION_TYPES, {"PREREQUISITE", "RELATED_TO", "CONTAINS"})


class PersonalWorkspaceRegressionTests(TestCase):
    """通过既有 URL 验证模块拆分后的状态流转和用户数据隔离。"""

    def setUp(self):
        self.user = User.objects.create_user(username="workspace-owner", password="x")
        self.other = User.objects.create_user(username="workspace-other", password="x")
        self.client.force_login(self.user)

    def test_focus_start_is_idempotent_and_end_closes_session(self):
        from knowledge.models import FocusSession

        first = self.client.post('/focus/start/')
        second = self.client.post('/focus/start/')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(FocusSession.objects.filter(user=self.user).count(), 1)
        self.assertEqual(self.client.post('/focus/end/').status_code, 200)
        self.assertFalse(FocusSession.objects.filter(
            user=self.user, end_time__isnull=True,
        ).exists())

    def test_task_completion_can_be_reversed(self):
        from knowledge.models import FocusTask

        response = self.client.post('/focus/task/add/', {'text': '复习关系模型'})
        self.assertEqual(response.status_code, 200)
        task_id = response.json()['task']['id']
        self.assertEqual(self.client.post('/focus/task/toggle/', {
            'id': task_id, 'done': 'true',
        }).status_code, 200)
        task = FocusTask.objects.get(pk=task_id)
        self.assertTrue(task.done)
        self.assertIsNotNone(task.completed_at)
        self.client.post('/focus/task/toggle/', {'id': task_id, 'done': 'false'})
        task.refresh_from_db()
        self.assertFalse(task.done)
        self.assertIsNone(task.completed_at)

    def test_other_users_task_cannot_be_deleted(self):
        from knowledge.models import FocusTask

        task = FocusTask.objects.create(user=self.other, text='他人的任务')
        response = self.client.post('/focus/task/delete/', {'id': task.id})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(FocusTask.objects.filter(pk=task.id).exists())

    def test_memo_save_and_other_user_access(self):
        from knowledge.models import MemoNote

        created = self.client.post('/memo/save/', {'title': '复习', 'content': '主键'})
        self.assertEqual(created.status_code, 200)
        memo_id = created.json()['memo']['id']
        updated = self.client.post('/memo/save/', {
            'id': memo_id, 'title': '复习笔记', 'content': '主键与外键',
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()['memo']['content'], '主键与外键')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get('/memo/get/', {'id': memo_id}).status_code, 404)
        self.assertEqual(self.client.post('/memo/delete/', {'id': memo_id}).status_code, 404)
        self.assertTrue(MemoNote.objects.filter(pk=memo_id, user=self.user).exists())
