"""Functional tests for the knowledge-point learning completion rule."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from .models import Classroom, ClassroomMember, Course, KnowledgeQuizAttempt, StudentMastery, WrongQuestion


class NodeLearningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user('node_teacher')
        cls.student = User.objects.create_user('node_student')
        cls.course = Course.objects.create(name='数据库', teacher=cls.teacher, neo4j_course_id='node_course')
        cls.room = Classroom.objects.create(name='数据库班', code='NODE01', teacher=cls.teacher)
        cls.room.courses.add(cls.course)
        ClassroomMember.objects.create(classroom=cls.room, student=cls.student)

    def setUp(self):
        self.client.force_login(self.student)
        self.questions = [{'type': 'single', 'stem': f'事务理解题 {i}',
                           'options': [{'key': k, 'text': f'选项 {k}'} for k in 'ABCD'],
                           'answer': answer} for i, answer in enumerate(['A', 'C'])]

    def start(self):
        with patch('knowledge.views._get_course_kps', return_value=[{'id': 'transaction', 'name': '事务', 'content': '操作整体成功或回滚。'}]), \
                patch('knowledge.llm_client.llm_client') as model:
            model.is_configured = True
            model.chat.return_value = {'content': json.dumps(self.questions)}
            return self.client.post('/study/node/start/', {'course_id': 'node_course', 'kp_id': 'transaction', 'read_confirmed': 'true'})

    def submit(self, attempt_id, answers):
        return self.client.post('/study/node/submit/', {'attempt_id': attempt_id, 'answers': json.dumps(answers)})

    def test_start_returns_questions_and_keeps_scoring_key_on_server(self):
        response = self.start()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['questions']), 2)
        self.assertNotIn('answer', response.json()['questions'][0])
        self.assertEqual(KnowledgeQuizAttempt.objects.get().questions[0]['answer'], 'A')

    def test_pass_lights_node_and_persists_after_login(self):
        result = self.submit(self.start().json()['attempt_id'], ['A', 'C'])
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()['passed'])
        self.assertEqual(result.json()['score'], 100)
        self.client.logout()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get('/mastery/my/?course_id=node_course').json()['mastered_ids'], ['transaction'])

    def test_failed_quiz_stays_unlit_and_records_review_question(self):
        result = self.submit(self.start().json()['attempt_id'], ['A', 'B'])
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['score'], 50)
        self.assertFalse(result.json()['passed'])
        self.assertFalse(StudentMastery.objects.exists())
        self.assertTrue(WrongQuestion.objects.filter(user=self.student, kp_name='事务').exists())

    def test_retry_requires_new_attempt_and_preserves_previous_result(self):
        attempt = self.start().json()['attempt_id']
        self.submit(attempt, ['B', 'B'])
        self.assertEqual(self.submit(attempt, ['A', 'C']).status_code, 409)
        self.assertTrue(self.submit(self.start().json()['attempt_id'], ['A', 'C']).json()['passed'])
        self.assertEqual(KnowledgeQuizAttempt.objects.filter(passed=True).count(), 1)
        self.assertEqual(KnowledgeQuizAttempt.objects.filter(passed=False).count(), 1)

    def test_incomplete_answers_allow_completion_before_scoring(self):
        attempt = self.start().json()['attempt_id']
        self.assertEqual(self.submit(attempt, ['A']).status_code, 400)
        self.assertIsNone(KnowledgeQuizAttempt.objects.get().submitted_at)
        self.assertEqual(self.submit(attempt, ['A', 'C']).status_code, 200)

    def test_expired_quiz_prompts_a_fresh_attempt(self):
        attempt = self.start().json()['attempt_id']
        KnowledgeQuizAttempt.objects.filter(id=attempt).update(created_at=timezone.now()-timedelta(hours=3))
        self.assertEqual(self.submit(attempt, ['A', 'C']).status_code, 409)
        self.assertFalse(StudentMastery.objects.exists())

    def test_invalid_model_output_does_not_create_an_assessment(self):
        self.questions[0]['answer'] = ''
        self.assertEqual(self.start().status_code, 502)
        self.assertFalse(KnowledgeQuizAttempt.objects.exists())

    def test_legacy_manual_controls_direct_learners_to_quiz(self):
        for route in ['/mastery/toggle/', '/study/master/']:
            response = self.client.post(route, {'course_id': 'node_course', 'kp_id': 'transaction', 'kp_name': '事务'})
            self.assertEqual(response.status_code, 409)
            self.assertTrue(response.json()['quiz_required'])
        self.assertFalse(StudentMastery.objects.exists())
