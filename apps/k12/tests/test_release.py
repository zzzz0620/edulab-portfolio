"""Regression checks for offline, repeatable portfolio behavior."""
import os
from pathlib import Path
import tempfile
import unittest

_runtime = tempfile.TemporaryDirectory()
os.environ['AI_TUTOR_PROVIDER'] = 'mock'
os.environ['AI_TUTOR_DATA_DIR'] = str(Path(_runtime.name) / 'data')
os.environ['AI_TUTOR_OUTPUT_DIR'] = str(Path(_runtime.name) / 'outputs')

from fastapi.testclient import TestClient
from web.app import app
from core.knowledge import k12_ai_knowledge as kb
from core.multimodal.game_exercise import generate_quiz


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_offline_status_does_not_claim_model_access(self):
        info = self.client.get('/api/info').json()
        self.assertFalse(info['llm_available'])
        self.assertEqual(info['providers'], [])
        self.assertEqual(self.client.get('/healthz').status_code, 200)

    def test_all_stage_lessons_have_usable_quizzes(self):
        for stage in ('L1', 'L2', 'L3', 'L4'):
            for module in kb.list_modules(stage):
                with self.subTest(stage=stage, module=module['module_id']):
                    content = kb.get_stage_content(module['module_id'], stage)
                    self.assertTrue(content['讲解'])
                    question = generate_quiz(module['module_id'], stage, count=1, llm=None)[0]
                    self.assertIn(question['answer'], range(len(question['options'])))

    def test_stage_selection_persists_for_learner(self):
        response = self.client.post('/api/select_stage', json={'user_id': 'release_stage', 'stage': 'L3'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/profile', params={'user_id': 'release_stage'}).json()['profile']['stage'], 'L3')

    def test_pre_and_post_assessment_are_persisted(self):
        for phase, variant in [('pre', 0), ('post', 1)]:
            body = {'user_id': 'release_assess', 'module_id': 'what_is_ai', 'stage': 'L2', 'phase': phase}
            question = self.client.post('/api/assessment', json=body)
            self.assertEqual(question.status_code, 200)
            self.assertTrue(question.json()['ok'])
            answer = generate_quiz('what_is_ai', 'L2', count=1, llm=None, variant=variant, textbook_id=kb.DEFAULT_TEXTBOOK)[0]['answer']
            result = self.client.post('/api/assessment', json={**body, 'answer': answer}).json()
            self.assertTrue(result['correct'])
        rows = self.client.get('/api/assessments', params={'user_id': 'release_assess'}).json()['assessments']
        self.assertEqual(rows[0]['pre'], 100)
        self.assertEqual(rows[0]['post'], 100)

    def test_supported_input_contract(self):
        response = self.client.post('/api/select_stage', json={'user_id': 'release_contract', 'stage': 'L5'})
        self.assertEqual(response.status_code, 422)
        response = self.client.post('/api/chat', json={'user_id': 'release_contract', 'message': ''})
        self.assertEqual(response.status_code, 422)

    def test_plain_python_exercise_is_unavailable_in_release(self):
        result = self.client.post('/api/run_code', json={'code': 'print(1 + 1)'})
        self.assertEqual(result.status_code, 403)

    def test_chat_returns_teaching_content_offline(self):
        response = self.client.post('/api/chat', json={'user_id': 'release_chat', 'message': '什么是人工智能', 'stage': 'L2', 'module_id': 'what_is_ai'})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(result.get('content'))
        self.assertIn('teacher', result)

    def test_no_user_id_creates_learner_session(self):
        response = self.client.post('/api/select_stage', json={'stage': 'L1'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['user_id'])

    def test_assessment_creates_session_and_unknown_module_is_clear(self):
        body = {'module_id': 'what_is_ai', 'stage': 'L2', 'phase': 'pre'}
        result = self.client.post('/api/assessment', json=body)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()['user_id'])
        result = self.client.post('/api/assessment', json={**body, 'module_id': 'not_a_course'})
        self.assertEqual(result.status_code, 404)

    def test_profile_read_requires_learner_identifier(self):
        self.assertEqual(self.client.get('/api/profile').status_code, 422)
        self.assertEqual(self.client.get('/api/assessments').status_code, 422)


if __name__ == '__main__':
    unittest.main()
