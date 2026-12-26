from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import uuid


# 知识点模型
class KnowledgePoint(models.Model):
    # 知识点唯一编码，如 kp001
    kp_id = models.CharField(max_length=20, unique=True, verbose_name="知识点编号")
    name = models.CharField(max_length=100, verbose_name="知识点名称")
    category = models.CharField(max_length=50, verbose_name="分类")
    difficulty = models.IntegerField(verbose_name="难度(1-5)")
    content = models.TextField(verbose_name="知识点详情")

    class Meta:
        verbose_name = "知识点"
        verbose_name_plural = "知识点"

    def __str__(self):
        return self.name


# 用户角色扩展模型
class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('student', '学生'),
        ('teacher', '老师'),
        ('admin', '管理员'),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, verbose_name="用户")
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='student', verbose_name="角色")
    is_approved = models.BooleanField(default=False, verbose_name="审核通过")
    avatar = models.CharField(max_length=20, blank=True, default='', verbose_name="头像")
    avatar_image = models.ImageField(upload_to='avatars/', blank=True, null=True, verbose_name="头像图片")

    # 专注学习中心：能量值（0-100，每日重置）
    energy = models.IntegerField(default=100, verbose_name="能量值")
    energy_date = models.DateField(null=True, blank=True, verbose_name="能量更新日期")

    # ---- LLM 模型切换：用户可选默认 / 自定义 API / 本地模型 ----
    LLM_PROVIDER_CHOICES = [
        ('default', '默认（平台）'),
        ('custom', '自定义 API'),
        ('local', '本地模型'),
    ]
    llm_provider = models.CharField(max_length=10, choices=LLM_PROVIDER_CHOICES, default='default', verbose_name="模型提供方")
    llm_api_key = models.CharField(max_length=200, blank=True, default='', verbose_name="API Key")
    llm_base_url = models.CharField(max_length=200, blank=True, default='', verbose_name="API 地址")
    llm_model = models.CharField(max_length=100, blank=True, default='', verbose_name="模型名")

    class Meta:
        verbose_name = "用户资料"
        verbose_name_plural = "用户资料"

    def __str__(self):
        return f"{self.user.username} - {self.get_role_display()}"

    def get_llm_config(self):
        """返回该用户生效的 LLM 配置 dict，'default' 返回 None（走全局 settings）。

        返回形如 {"api_key": ..., "base_url": ..., "model": ...}，
        供 llm_client 在每个请求内按用户动态切换模型/接口。
        """
        if self.llm_provider == 'custom':
            return {
                "api_key": self.llm_api_key.strip(),
                "base_url": self.llm_base_url.strip() or 'https://api.deepseek.com',
                "model": self.llm_model.strip() or 'deepseek-chat',
            }
        if self.llm_provider == 'local':
            # Ollama 等本地 OpenAI 兼容服务：无需真实 key，用占位 key 通过校验
            return {
                "api_key": 'ollama',
                "base_url": self.llm_base_url.strip() or 'http://localhost:11434',
                "model": self.llm_model.strip() or 'qwen2.5:7b',
            }
        return None


# 课程模型（SQLite + 同步 Neo4j）
class Course(models.Model):
    name = models.CharField(max_length=100, verbose_name="课程名称")
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="创建者")
    description = models.TextField(blank=True, default='', verbose_name="课程描述")
    neo4j_course_id = models.CharField(max_length=50, unique=True, verbose_name="Neo4j课程ID")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "课程"
        verbose_name_plural = "课程"

    def __str__(self):
        return self.name


# 班级模型
class Classroom(models.Model):
    name = models.CharField(max_length=100, verbose_name="班级名称")
    code = models.CharField(max_length=6, unique=True, verbose_name="班级代号")
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='owned_classrooms', verbose_name="班主任")
    courses = models.ManyToManyField(Course, blank=True, related_name='classrooms', verbose_name="关联课程")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "班级"
        verbose_name_plural = "班级"

    def __str__(self):
        return f"{self.name}（{self.code}）"

    def member_count(self):
        return self.members.count()


# 班级成员模型
class ClassroomMember(models.Model):
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='members', verbose_name="班级")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='joined_classrooms', verbose_name="学生")
    joined_at = models.DateTimeField(auto_now_add=True, verbose_name="加入时间")

    class Meta:
        verbose_name = "班级成员"
        verbose_name_plural = "班级成员"
        unique_together = ['classroom', 'student']

    def __str__(self):
        return f"{self.student.username} @ {self.classroom.name}"


# 班级讨论帖
class ClassPost(models.Model):
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='posts', verbose_name="班级")
    author = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="发帖人")
    content = models.TextField(verbose_name="内容")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="发帖时间")

    class Meta:
        verbose_name = "讨论帖"
        verbose_name_plural = "讨论帖"
        ordering = ['created_at']

    def __str__(self):
        return f"{self.author.username}: {self.content[:30]}"


# 班级资料文件
class ClassDocument(models.Model):
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='documents', verbose_name="班级")
    uploaded_by = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="上传者")
    filename = models.CharField(max_length=200, verbose_name="文件名")
    file = models.FileField(upload_to='class_docs/%Y/%m/', verbose_name="文件")
    uploaded_at = models.DateTimeField(auto_now_add=True, verbose_name="上传时间")

    class Meta:
        verbose_name = "班级资料"
        verbose_name_plural = "班级资料"

    def __str__(self):
        return self.filename


# 智能问答聊天记录
class ChatMessage(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="用户")
    course_id = models.CharField(max_length=50, verbose_name="课程ID")
    role = models.CharField(max_length=10, choices=[('user', '学生'), ('assistant', 'AI')], verbose_name="角色")
    content = models.TextField(verbose_name="内容")
    sources = models.TextField(blank=True, default='', verbose_name="引用来源")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    class Meta:
        verbose_name = "聊天记录"
        verbose_name_plural = "聊天记录"
        ordering = ['created_at']


# 学生知识点掌握记录
class StudentMastery(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="学生")
    course_id = models.CharField(max_length=50, verbose_name="课程ID")
    kp_id = models.CharField(max_length=50, verbose_name="知识点ID")
    mastered_at = models.DateTimeField(auto_now_add=True, verbose_name="掌握时间")

    class Meta:
        verbose_name = "掌握记录"
        verbose_name_plural = "掌握记录"
        unique_together = ['user', 'course_id', 'kp_id']


class KnowledgeQuizAttempt(models.Model):
    """Server-held answer key and result for one knowledge-point assessment."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    course_id = models.CharField(max_length=50)
    kp_id = models.CharField(max_length=50)
    kp_name = models.CharField(max_length=200)
    questions = models.JSONField()
    answers = models.JSONField(default=list)
    score = models.PositiveSmallIntegerField(null=True)
    passed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True)


# 学习徽章
class UserBadge(models.Model):
    BADGES = {
        'newcomer':    {'name': '🌱 初学者', 'desc': '注册学习平台', 'icon': '🌱'},
        'explorer':    {'name': '📚 知识探索者', 'desc': '累计掌握10个知识点', 'icon': '📚'},
        'scholar':     {'name': '🧠 小学者', 'desc': '累计掌握30个知识点', 'icon': '🧠'},
        'master':      {'name': '🎓 知识大师', 'desc': '累计掌握50个知识点', 'icon': '🎓'},
        'asker':       {'name': '💬 勤学好问', 'desc': '问答次数达到10次', 'icon': '💬'},
        'practitioner':{'name': '📝 练习达人', 'desc': '完成5次习题测试', 'icon': '📝'},
        'perfect':     {'name': '🎯 满分学霸', 'desc': '任意测试获得满分', 'icon': '🎯'},
        'streak3':     {'name': '🔥 三日坚持', 'desc': '3天内都有学习活动', 'icon': '🔥'},
        'streak7':     {'name': '💪 周坚持', 'desc': '连续7天有学习活动', 'icon': '💪'},
        'helper':      {'name': '🤝 班级活跃', 'desc': '在班级讨论区发言5次', 'icon': '🤝'},
    }

    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="用户")
    badge_key = models.CharField(max_length=20, choices=[(k, v['name']) for k, v in BADGES.items()], verbose_name="徽章")
    earned_at = models.DateTimeField(auto_now_add=True, verbose_name="获得时间")

    class Meta:
        verbose_name = "学习徽章"
        verbose_name_plural = "学习徽章"
        unique_together = ['user', 'badge_key']


# 每日打卡
class DailyCheckIn(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="用户")
    date = models.DateField(auto_now_add=True, verbose_name="打卡日期")

    class Meta:
        verbose_name = "每日打卡"
        verbose_name_plural = "每日打卡"


# 学习任务（教师发布）
class LearningTask(models.Model):
    TASK_TYPE_CHOICES = [
        ('quiz', '在线测验'),
        ('doc', '资料任务'),
        ('homework', '作业'),
    ]
    GRADING_MODE_CHOICES = [
        ('ai', 'AI批改'),
        ('manual', '手动批改'),
    ]

    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='tasks', verbose_name="班级")
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="发布者")
    title = models.CharField(max_length=200, verbose_name="任务标题")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, verbose_name="关联课程")
    kp_ids = models.TextField(blank=True, default='', verbose_name="知识点ID列表（逗号分隔）")
    task_type = models.CharField(max_length=10, choices=TASK_TYPE_CHOICES, default='quiz', verbose_name="任务类型")
    description = models.TextField(blank=True, default='', verbose_name="任务说明")
    deadline = models.DateTimeField(null=True, blank=True, verbose_name="截止时间")
    is_published = models.BooleanField(default=False, verbose_name="是否发布")
    published_at = models.DateTimeField(null=True, blank=True, verbose_name="发布时间")
    grading_mode = models.CharField(max_length=10, choices=GRADING_MODE_CHOICES, default='ai', verbose_name="主观题批改方式")
    answer_published = models.BooleanField(default=False, verbose_name="答案是否发布")
    attachment = models.FileField(upload_to='task_attachments/%Y/%m/', blank=True, null=True, verbose_name="任务附件")
    attachment_name = models.CharField(max_length=200, blank=True, default='', verbose_name="附件文件名")
    questions_json = models.TextField(blank=True, default='', verbose_name="试题JSON")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "学习任务"
        verbose_name_plural = "学习任务"
        ordering = ['-created_at']

    @property
    def kp_count(self):
        if not self.kp_ids:
            return 0
        return len([k for k in self.kp_ids.split(",") if k.strip()])

    def __str__(self):
        return f"{self.title} @ {self.classroom.name}"


# 学生任务提交
class TaskSubmission(models.Model):
    GRADED_BY_CHOICES = [
        ('auto', '自动'),
        ('ai', 'AI'),
        ('teacher', '教师'),
    ]

    task = models.ForeignKey(LearningTask, on_delete=models.CASCADE, related_name='submissions', verbose_name="任务")
    student = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="学生")
    answers_json = models.TextField(blank=True, default='', verbose_name="学生答案JSON")
    attachment = models.FileField(upload_to='task_submissions/%Y/%m/', blank=True, null=True, verbose_name="作答附件")
    attachment_name = models.CharField(max_length=200, blank=True, default='', verbose_name="附件文件名")
    submitted_at = models.DateTimeField(null=True, blank=True, verbose_name="提交时间")
    score = models.FloatField(null=True, blank=True, verbose_name="得分")
    feedback = models.TextField(blank=True, default='', verbose_name="批改反馈")
    graded = models.BooleanField(default=False, verbose_name="是否已批改")
    graded_by = models.CharField(max_length=10, blank=True, default='', choices=GRADED_BY_CHOICES, verbose_name="批改方式")

    class Meta:
        verbose_name = "任务提交"
        verbose_name_plural = "任务提交"
        unique_together = ['task', 'student']

    def __str__(self):
        return f"{self.student.username} @ {self.task.title}"


# 错题本
class WrongQuestion(models.Model):
    SOURCE_CHOICES = [
        ('task', '教师任务'),
        ('practice', '平时练习'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wrong_questions', verbose_name="学生")
    course_id = models.CharField(max_length=50, verbose_name="课程ID")
    kp_name = models.CharField(max_length=200, blank=True, default='', verbose_name="知识点名（空=未分类）")
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, verbose_name="来源")
    source_id = models.IntegerField(null=True, blank=True, verbose_name="来源任务ID")
    qtype = models.CharField(max_length=10, default='single', verbose_name="题型")
    stem = models.TextField(verbose_name="题干")
    options_json = models.TextField(blank=True, default='', verbose_name="选项JSON")
    answer = models.TextField(blank=True, default='', verbose_name="标准答案")
    my_answer = models.TextField(blank=True, default='', verbose_name="我的错误答案")
    stem_hash = models.CharField(max_length=32, db_index=True, verbose_name="题干去重哈希")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="加入时间")

    class Meta:
        verbose_name = "错题"
        verbose_name_plural = "错题"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} 错题 #{self.id}"


# 生成的教学视频（幻灯片 + 讲解文本），后台异步生成并持久化
class GeneratedVideo(models.Model):
    KIND_CHOICES = [
        ('student', '学生端'),
        ('teacher', '教师端'),
    ]
    STATUS_CHOICES = [
        ('generating', '生成中'),
        ('done', '已完成'),
        ('error', '失败'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='generated_videos', verbose_name="用户")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, verbose_name="类型")
    course_id = models.CharField(max_length=50, blank=True, default='', verbose_name="课程ID")
    title = models.CharField(max_length=200, blank=True, default='', verbose_name="视频标题")
    slides_json = models.TextField(blank=True, default='', verbose_name="幻灯片JSON")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='generating', verbose_name="状态")
    progress = models.CharField(max_length=20, blank=True, default='', verbose_name="进度")
    error = models.TextField(blank=True, default='', verbose_name="错误信息")
    extra_json = models.TextField(blank=True, default='', verbose_name="附加信息JSON")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "生成视频"
        verbose_name_plural = "生成视频"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} 视频 #{self.id} ({self.get_status_display()})"


# 用户提交的推荐视频链接（教师直接采用；学生需教师审核通过后采用）
class VideoRecommendation(models.Model):
    STATUS_CHOICES = [
        ('pending', '待审核'),
        ('approved', '已采用'),
        ('rejected', '已拒绝'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='video_recommendations', verbose_name="提交人")
    course_id = models.CharField(max_length=50, verbose_name="课程ID")
    course_name = models.CharField(max_length=100, blank=True, default='', verbose_name="课程名称")
    title = models.CharField(max_length=200, verbose_name="视频标题")
    url = models.CharField(max_length=500, verbose_name="视频链接")
    category = models.CharField(max_length=100, blank=True, default='', verbose_name="知识点分类")
    remark = models.TextField(blank=True, default='', verbose_name="推荐理由")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending', verbose_name="状态")
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_videos', verbose_name="审核人")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="提交时间")
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name="审核时间")

    class Meta:
        verbose_name = "推荐视频"
        verbose_name_plural = "推荐视频"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} 推荐 {self.title} ({self.get_status_display()})"


# 知识点推荐视频（检索弹窗「相关视频」列表用，绑定具体知识点）
class KpVideoRecommendation(models.Model):
    STATUS_CHOICES = [
        ('pending', '待审核'),
        ('approved', '已采用'),
        ('rejected', '已拒绝'),
    ]

    kp_id = models.CharField(max_length=50, verbose_name="知识点ID")
    kp_name = models.CharField(max_length=200, blank=True, default='', verbose_name="知识点名")
    course_id = models.CharField(max_length=50, blank=True, default='', verbose_name="所属课程ID")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='kp_video_recommendations', verbose_name="提交人")
    title = models.CharField(max_length=200, verbose_name="视频标题")
    url = models.CharField(max_length=500, verbose_name="视频链接")
    remark = models.TextField(blank=True, default='', verbose_name="推荐理由")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending', verbose_name="状态")
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_kp_videos', verbose_name="审核人")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="提交时间")
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name="审核时间")

    class Meta:
        verbose_name = "知识点推荐视频"
        verbose_name_plural = "知识点推荐视频"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} 推荐 {self.title} ({self.get_status_display()})"


# 视频点赞（同一用户对同一链接只能一次；内置视频与推荐视频统一按链接标识）
class VideoLike(models.Model):
    url = models.CharField(max_length=500, default='', verbose_name="视频链接")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='video_likes', verbose_name="用户")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="点赞时间")

    class Meta:
        verbose_name = "视频点赞"
        verbose_name_plural = "视频点赞"
        unique_together = ['url', 'user']


# 专注学习中心：专注会话（计时持久化 + 时长统计）
class FocusSession(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='focus_sessions', verbose_name="用户")
    start_time = models.DateTimeField(verbose_name="开始时间")
    end_time = models.DateTimeField(null=True, blank=True, verbose_name="结束时间")

    class Meta:
        verbose_name = "专注会话"
        verbose_name_plural = "专注会话"
        ordering = ['-start_time']

    def duration_minutes(self):
        from django.utils import timezone
        end = self.end_time or timezone.now()
        return max(0, round((end - self.start_time).total_seconds() / 60))

    def __str__(self):
        return f"{self.user.username} 专注会话 #{self.id}"


# 专注学习中心：任务清单
class FocusTask(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='focus_tasks', verbose_name="用户")
    text = models.CharField(max_length=200, verbose_name="任务内容")
    done = models.BooleanField(default=False, verbose_name="是否完成")
    created_at = models.DateTimeField(default=timezone.now, verbose_name="发布时间")
    deadline = models.DateTimeField(null=True, blank=True, verbose_name="结束时间（截止）")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="完成时间")

    class Meta:
        verbose_name = "专注任务"
        verbose_name_plural = "专注任务"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username}: {self.text[:20]}"


# 我的文档与笔记（个人学习空间：上传 PDF/DOCX，附笔记）
class UserDocument(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_documents', verbose_name="用户")
    file = models.FileField(upload_to='user_docs/%Y/%m/', verbose_name="文件")
    filename = models.CharField(max_length=255, verbose_name="文件名")
    note = models.TextField(blank=True, default='', verbose_name="笔记")
    created_at = models.DateTimeField(default=timezone.now, verbose_name="上传时间")

    class Meta:
        verbose_name = "我的文档"
        verbose_name_plural = "我的文档"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username}: {self.filename}"


# 备忘录笔记（个人学习空间：AI文档解析后新建/整理的笔记）
class MemoNote(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='memo_notes', verbose_name="用户")
    title = models.CharField(max_length=200, verbose_name="标题")
    content = models.TextField(blank=True, default='', verbose_name="内容")
    created_at = models.DateTimeField(default=timezone.now, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        verbose_name = "备忘录"
        verbose_name_plural = "备忘录"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username}: {self.title}"
