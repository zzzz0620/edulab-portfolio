"""Exercise existing teaching routes with synthetic classroom data, no live AI or Neo4j."""
import io
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from knowledge.models import Classroom, ClassroomMember, Course, TaskSubmission, WrongQuestion


class TeachingWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user('workflow_teacher')
        cls.teacher.userprofile.role = 'teacher'
        cls.teacher.userprofile.is_approved = True
        cls.teacher.userprofile.save()
        cls.student = User.objects.create_user('workflow_student')
        cls.peer = User.objects.create_user('workflow_peer')
        cls.room = Classroom.objects.create(name='示例数据库班', code='CASE01', teacher=cls.teacher)
        cls.course = Course.objects.create(name='示例数据库课', teacher=cls.teacher, neo4j_course_id='workflow_db')
        cls.room.courses.add(cls.course)
        ClassroomMember.objects.create(classroom=cls.room, student=cls.student)
        ClassroomMember.objects.create(classroom=cls.room, student=cls.peer)

    def create_task(self, task_type='quiz', published=True):
        self.client.force_login(self.teacher)
        questions = [{'type':'single', 'stem':'转账的扣款与入账一起成功或回滚体现什么？',
                      'options':['原子性','索引'], 'answer':'A', 'score':100, 'kp':'事务'}]
        result = self.client.post(f'/class/{self.room.id}/task/create/', {
            'title':'数据库课堂练习', 'course_id':self.course.neo4j_course_id,
            'task_type':task_type, 'grading_mode':'manual', 'description':'说明事务原子性。',
            'is_published':'true' if published else 'false',
            'questions_json':json.dumps(questions,ensure_ascii=False) if task_type=='quiz' else '',
        })
        self.assertEqual(result.status_code,200,result.content)
        return result.json()['task']['id']

    @patch('knowledge.team_ai.is_available', return_value=False)
    def test_uploaded_text_returns_body_and_candidate_nodes(self, _available):
        self.client.force_login(self.teacher)
        text='1. 事务\n事务把多个数据库操作组织为一个工作单元。\n2. 索引\n索引辅助定位数据，但需要维护成本。'
        result=self.client.post('/upload/',{'file':SimpleUploadedFile('notes.txt',text.encode('utf-8'))})
        self.assertEqual(result.status_code,200)
        self.assertIn('事务',result.json()['text'])
        self.assertIn('事务',[n['name'] for n in result.json()['kp_suggestions']])

    @patch('knowledge.team_ai.is_available', return_value=False)
    def test_uploaded_docx_is_parsed_without_a_model(self, _available):
        from docx import Document
        doc=Document();doc.add_paragraph('1. 关系模型');doc.add_paragraph('关系模型以表组织数据，行表示记录，列表示属性。')
        stream=io.BytesIO();doc.save(stream)
        self.client.force_login(self.teacher)
        result=self.client.post('/upload/',{'file':SimpleUploadedFile('notes.docx',stream.getvalue())})
        self.assertEqual(result.status_code,200)
        self.assertIn('关系模型',result.json()['text'])

    def test_published_quiz_is_graded_and_teacher_sees_progress(self):
        task_id=self.create_task(published=False)
        self.assertEqual(self.client.post(f'/task/{task_id}/publish/').status_code,200)
        self.client.force_login(self.student)
        response=self.client.post(f'/task/{task_id}/submit/',{'answers_json':json.dumps({'0':'A'})})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['submission']['score'],100)
        self.client.force_login(self.teacher)
        result=self.client.get(f'/task/{task_id}/submissions/').json()
        self.assertEqual(len(result['submitted']),1)
        self.assertEqual(result['unsubmitted'][0]['student_id'],self.peer.id)

    def test_wrong_quiz_answer_is_recorded_for_review(self):
        task_id=self.create_task()
        self.client.force_login(self.student)
        response=self.client.post(f'/task/{task_id}/submit/',{'answers_json':json.dumps({'0':'B'})})
        self.assertEqual(response.json()['submission']['score'],0)
        self.assertTrue(WrongQuestion.objects.filter(user=self.student,kp_name='事务').exists())

    def test_homework_submission_and_teacher_feedback(self):
        task_id=self.create_task(task_type='homework')
        self.client.force_login(self.student)
        response=self.client.post(f'/task/{task_id}/submit/',{'answers_json':json.dumps({'response':'转账失败时整体回滚。'})})
        self.assertEqual(response.status_code,200)
        self.assertFalse(response.json()['submission']['graded'])
        self.client.force_login(self.teacher)
        result=self.client.post(f'/task/{task_id}/grade_manual/',{'student_id':self.student.id,'score':'88','feedback':'理解正确，补充失败回滚的过程。'})
        self.assertEqual(result.status_code,200)
        submission=TaskSubmission.objects.get(task_id=task_id,student=self.student)
        self.assertEqual(submission.score,88)
        self.assertEqual(submission.graded_by,'teacher')
        self.client.force_login(self.student)
        result=self.client.get(f'/task/{task_id}/my_submission/').json()
        self.assertIn('理解正确',result['submission']['feedback'])
