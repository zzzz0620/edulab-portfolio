"""A node becomes mastered only after a server-graded knowledge quiz."""
import json
from datetime import timedelta
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import Course, KnowledgeQuizAttempt, StudentMastery

PASS_SCORE = 80


def accessible_course(user, course_id):
    course = Course.objects.filter(neo4j_course_id=course_id).first()
    if course and (user.is_staff or course.teacher_id == user.id
                   or course.classrooms.filter(members__student=user).exists()
                   or course.classrooms.filter(teacher=user).exists()):
        return course
    return None


def normalize_questions(raw):
    from ..views import _parse_quiz_json
    questions = _parse_quiz_json(raw)
    if not questions or len(questions) != 2:
        return None
    clean = []
    for q in questions:
        if not isinstance(q, dict) or q.get('type') != 'single':
            return None
        stem, options = q.get('stem'), q.get('options')
        if not isinstance(stem, str) or not stem.strip() or not isinstance(options, list) or len(options) != 4:
            return None
        normalized = []
        for i, option in enumerate(options):
            key = chr(65 + i)
            if not isinstance(option, dict) or option.get('key') != key or not isinstance(option.get('text'), str) or not option['text'].strip():
                return None
            normalized.append({'key': key, 'text': option['text'][:1000]})
        if q.get('answer') not in ['A', 'B', 'C', 'D']:
            return None
        clean.append({'stem': stem[:2000], 'options': normalized, 'answer': q['answer']})
    return clean


@login_required
@require_POST
def start(request):
    course_id = request.POST.get('course_id', '').strip()
    kp_id = request.POST.get('kp_id', '').strip()
    course = accessible_course(request.user, course_id)
    if not course:
        return JsonResponse({'error': '请先加入该课程的班级。'}, status=403)
    if request.POST.get('read_confirmed') != 'true':
        return JsonResponse({'error': '请先完成学习并确认。'}, status=400)
    from ..views import _get_course_kps
    kp = next((k for k in _get_course_kps(course_id) if k['id'] == kp_id), None)
    if not kp:
        return JsonResponse({'error': '当前课程中未找到该知识点。'}, status=404)
    from ..llm_client import llm_client, build_quiz_prompt
    if not llm_client.is_configured:
        return JsonResponse({'error': '请先配置模型接口，才能生成知识点小测。'}, status=503)
    result = llm_client.chat(build_quiz_prompt(course.name, [kp], types=['single'], count=2), max_tokens=1800)
    questions = normalize_questions(result.get('content', ''))
    if 'error' in result or not questions:
        return JsonResponse({'error': '暂未生成有效的两道单选题，请重试。'}, status=502)
    attempt = KnowledgeQuizAttempt.objects.create(user=request.user, course_id=course_id, kp_id=kp_id,
                                                  kp_name=kp['name'], questions=questions)
    return JsonResponse({'attempt_id': str(attempt.id), 'pass_score': PASS_SCORE,
                         'questions': [{'stem': q['stem'], 'options': q['options']} for q in questions]})


@login_required
@require_POST
@transaction.atomic
def submit(request):
    try:
        attempt_id = UUID(request.POST.get('attempt_id', ''))
        answers = json.loads(request.POST.get('answers', ''))
    except (ValueError, TypeError):
        return JsonResponse({'error': '请提交有效的小测与答案。'}, status=400)
    attempt = KnowledgeQuizAttempt.objects.select_for_update().filter(id=attempt_id, user=request.user).first()
    if not attempt:
        return JsonResponse({'error': '未找到本人的小测。'}, status=404)
    if not accessible_course(request.user, attempt.course_id):
        return JsonResponse({'error': '已不在该课程班级中。'}, status=403)
    if attempt.submitted_at:
        return JsonResponse({'error': '本次小测已提交，请开始新的小测。'}, status=409)
    if timezone.now() - attempt.created_at > timedelta(hours=2):
        return JsonResponse({'error': '小测已过期，请重新开始。'}, status=409)
    if not isinstance(answers, list) or len(answers) != len(attempt.questions) or any(a not in ['A', 'B', 'C', 'D'] for a in answers):
        return JsonResponse({'error': '请完成每道题再提交。'}, status=400)
    correct = [a == q['answer'] for a, q in zip(answers, attempt.questions)]
    attempt.answers = answers
    attempt.score = round(100 * sum(correct) / len(correct))
    attempt.passed = attempt.score >= PASS_SCORE
    attempt.submitted_at = timezone.now()
    attempt.save(update_fields=['answers', 'score', 'passed', 'submitted_at'])
    if attempt.passed:
        StudentMastery.objects.get_or_create(user=request.user, course_id=attempt.course_id, kp_id=attempt.kp_id)
    else:
        from ..views import _save_wrong_question
        for i, ok in enumerate(correct):
            if not ok:
                q = attempt.questions[i]
                _save_wrong_question(request.user, attempt.course_id, attempt.kp_name, 'practice', None,
                                     'single', q['stem'], q['options'], q['answer'], answers[i])
    return JsonResponse({'passed': attempt.passed, 'score': attempt.score, 'pass_score': PASS_SCORE,
                         'kp_id': attempt.kp_id, 'course_id': attempt.course_id,
                         'feedback': [{'correct': ok, 'answer': q['answer']} for ok, q in zip(correct, attempt.questions)]})
