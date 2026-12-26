from django.urls import path
from . import views
from .view_modules import node_learning

urlpatterns = [
    # 首页
    path('', views.index_page, name='index'),

    # 认证
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),

    # 页面
    path('show/', views.graph_page, name='graph_show'),
    path('student/', views.student_page, name='student'),
    path('teacher/', views.teacher_page, name='teacher'),

    # 管理员
    path('manage/users/', views.admin_users_view, name='admin_users'),
    path('manage/approve/<int:user_id>/', views.approve_user, name='approve_user'),
    path('manage/approve-batch/', views.batch_approve_users, name='batch_approve_users'),
    path('manage/delete/<int:user_id>/', views.delete_user, name='delete_user'),
    path('manage/classrooms/', views.admin_classroom_mastery, name='admin_classroom_mastery'),

    # API 接口
    path('graph/', views.get_graph_data, name='graph_api'),
    path('recommend/', views.recommend_api, name='recommend'),
    path('kp/add/', views.add_kp, name='add_kp'),
    path('kp/del/', views.del_kp, name='del_kp'),
    path('kp/edit/', views.edit_kp, name='edit_kp'),
    path('courses/', views.list_courses, name='list_courses'),
    path('course/videos/', views.course_videos, name='course_videos'),

    # 个人主页 + 视频链接推荐
    path('profile/', views.profile_page, name='profile'),
    path('profile/avatar/', views.update_avatar, name='update_avatar'),
    path('profile/account/', views.update_account, name='update_account'),
    path('profile/llm-config/', views.save_llm_config, name='save_llm_config'),
    path('video/recommend/submit/', views.video_recommend_submit, name='video_recommend_submit'),
    path('video/recommend/list/', views.video_recommend_list, name='video_recommend_list'),
    path('video/recommend/review/', views.video_recommend_review, name='video_recommend_review'),
    path('video/bilibili-search/', views.bilibili_search, name='bilibili_search'),
    path('kp-video/list/', views.kp_video_list, name='kp_video_list'),
    path('kp-video/like/', views.kp_video_like, name='kp_video_like'),

    # 文档上传解析
    path('upload/', views.upload_doc, name='upload_doc'),
    path('extract/', views.extract_kp, name='extract_kp'),
    path('extract/confirm/', views.confirm_extract_kps, name='confirm_extract_kps'),

    # 课程管理
    path('course/create/', views.create_course, name='create_course'),
    path('course/my/', views.list_my_courses, name='list_my_courses'),
    path('course/delete/<int:course_id>/', views.delete_course, name='delete_course'),
    path('course/edit/<int:course_id>/', views.edit_course, name='edit_course'),

    # 班级管理
    path('class/create/', views.create_classroom, name='create_classroom'),
    path('class/join/', views.join_classroom, name='join_classroom'),
    path('class/my/', views.my_classrooms, name='my_classrooms'),
    path('class/<int:room_id>/', views.class_detail, name='class_detail'),
    path('class/<int:room_id>/remove/<int:user_id>/', views.remove_member, name='remove_member'),
    path('class/<int:room_id>/courses/', views.update_class_courses, name='update_class_courses'),
    path('class/<int:room_id>/rename/', views.rename_classroom, name='rename_classroom'),
    path('class/<int:room_id>/delete/', views.delete_classroom, name='delete_classroom'),

    # 班级空间
    path('class/<int:room_id>/space/', views.class_space, name='class_space'),
    path('class/<int:room_id>/post/', views.create_post, name='create_post'),
    path('class/<int:room_id>/posts/', views.class_posts, name='class_posts'),
    path('class/<int:room_id>/docs/', views.class_docs, name='class_docs'),
    path('class/<int:room_id>/upload/', views.upload_class_doc, name='upload_class_doc'),
    path('class/<int:room_id>/leaderboard/', views.class_leaderboard, name='class_leaderboard'),
    path('class/<int:room_id>/task/create/', views.task_create, name='task_create'),
    path('class/<int:room_id>/task/list/', views.task_list, name='task_list'),
    path('class/<int:room_id>/task/generate/', views.task_generate_quiz, name='task_generate_quiz'),
    path('task/<int:task_id>/', views.task_detail, name='task_detail'),
    path('task/<int:task_id>/edit/', views.task_edit, name='task_edit'),
    path('task/<int:task_id>/delete/', views.task_delete, name='task_delete'),
    path('task/<int:task_id>/publish/', views.task_publish, name='task_publish'),
    path('task/<int:task_id>/publish_answer/', views.task_publish_answer, name='task_publish_answer'),
    path('task/<int:task_id>/submit/', views.task_submit, name='task_submit'),
    path('task/<int:task_id>/submissions/', views.task_submissions, name='task_submissions'),
    path('task/<int:task_id>/my_submission/', views.task_my_submission, name='task_my_submission'),
    path('task/<int:task_id>/grade_ai/', views.task_grade_ai, name='task_grade_ai'),
    path('task/<int:task_id>/grade_manual/', views.task_grade_manual, name='task_grade_manual'),
    path('task/<int:task_id>/page/', views.task_detail_page, name='task_detail_page'),

    # 错题本
    path('wrongbook/list/', views.wrongbook_list, name='wrongbook_list'),
    path('wrongbook/remove/', views.wrongbook_remove, name='wrongbook_remove'),
    path('wrongbook/practice/', views.wrongbook_practice, name='wrongbook_practice'),

    # 保存的视频
    path('video/list/', views.video_list, name='video_list'),
    path('video/delete/', views.video_delete, name='video_delete'),

    # 智能问答
    path('qa/ask/', views.qa_ask, name='qa_ask'),
    path('qa/stream/', views.qa_stream, name='qa_stream'),
    path('qa/history/', views.qa_history, name='qa_history'),
    path('qa/lecture/', views.qa_lecture, name='qa_lecture'),
    path('qa/lecture/stream/', views.qa_lecture_stream, name='qa_lecture_stream'),
    path('qa/lecture_audio/', views.qa_lecture_audio, name='qa_lecture_audio'),

    # 掌握度
    path('mastery/toggle/', views.toggle_mastery, name='toggle_mastery'),
    path('mastery/my/', views.get_my_mastery, name='get_my_mastery'),
    path('study/node/start/', node_learning.start, name='node_quiz_start'),
    path('study/node/submit/', node_learning.submit, name='node_quiz_submit'),
    path('mastery/stats/', views.mastery_stats, name='mastery_stats'),
    path('mastery/plan/', views.generate_plan, name='generate_plan'),
    path('mastery/plan/stream/', views.generate_plan_stream, name='generate_plan_stream'),
    path('teacher/video/slides/', views.teacher_video_slides, name='teacher_video_slides'),

    # 图谱AI智能研习
    path('study/kps/', views.study_kps, name='study_kps'),
    path('study/map/', views.study_step1, name='study_step1'),
    path('study/map/stream/', views.study_step1_stream, name='study_step1_stream'),
    path('study/explain/stream/', views.study_kp_explain_stream, name='study_kp_explain_stream'),
    path('study/path/stream/', views.study_learning_path_stream, name='study_learning_path_stream'),
    path('study/video/slides/', views.study_video_slides, name='study_video_slides'),
    path('study/video/audio/', views.study_slide_audio, name='study_slide_audio'),
    path('study/test/', views.study_step3, name='study_step3'),
    path('study/feedback/', views.study_step4, name='study_step4'),
    path('study/feedback/stream/', views.study_step4_stream, name='study_step4_stream'),
    path('study/master/', views.study_master, name='study_master'),
    path('study/review_graph/', views.study_review_graph, name='study_review_graph'),
    path('study/activity/', views.study_activity, name='study_activity'),
    path('student/report/', views.student_report, name='student_report'),
    path('study/ai-path/', views.ai_learning_path, name='ai_learning_path'),
    path('personal/stats/', views.personal_stats, name='personal_stats'),
    path('personal/report/', views.learning_report, name='learning_report'),
    path('user/level/', views.user_level, name='user_level'),
    path('user/checkin/', views.check_in, name='check_in'),
    path('user/checkin/status/', views.checkin_status, name='checkin_status'),
    path('student/ppt/download/', views.student_ppt_download, name='student_ppt_download'),
    path('teacher/ppt/download/', views.teacher_ppt_download, name='teacher_ppt_download'),

    # 专注学习中心
    path('focus/overview/', views.focus_overview, name='focus_overview'),
    path('focus/start/', views.focus_start, name='focus_start'),
    path('focus/end/', views.focus_end, name='focus_end'),
    path('focus/tasks/', views.focus_tasks, name='focus_tasks'),
    path('focus/task/add/', views.focus_task_add, name='focus_task_add'),
    path('focus/task/toggle/', views.focus_task_toggle, name='focus_task_toggle'),
    path('focus/task/delete/', views.focus_task_delete, name='focus_task_delete'),
    path('focus/stats/', views.focus_stats, name='focus_stats'),
    path('focus/timer/stats/', views.focus_timer_stats, name='focus_timer_stats'),
    path('focus/sessions/', views.focus_sessions, name='focus_sessions'),

    # 我的文档与笔记
    path('docs/my/upload/', views.user_doc_upload, name='user_doc_upload'),
    path('docs/my/list/', views.user_doc_list, name='user_doc_list'),
    path('docs/my/delete/', views.user_doc_delete, name='user_doc_delete'),
    path('docs/my/note/', views.user_doc_save_note, name='user_doc_save_note'),

    # AI文档解析 + 备忘录笔记
    path('docs/my/ai-parse/', views.ai_doc_parse, name='ai_doc_parse'),
    path('memo/list/', views.memo_list, name='memo_list'),
    path('memo/get/', views.memo_get, name='memo_get'),
    path('memo/save/', views.memo_save, name='memo_save'),
    path('memo/delete/', views.memo_delete, name='memo_delete'),
]
