from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from accounts.services import role_for
from courses.models import CourseClass, KnowledgePoint
from courses.serializers import catalog_path_data
from courses.selectors import manageable_courses
from .datasets import datasets_map_for_questions
from .models import Attempt, Practice, ProgrammingDataset, Question


class AttemptSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.SerializerMethodField()
    student_number = serializers.CharField(source='student.account_profile.student_number', read_only=True)

    class Meta:
        model = Attempt
        fields = (
            'id', 'student_id', 'student_name', 'student_number', 'attempt_number',
            'answers', 'result_details', 'score', 'total_score', 'percentage',
            'passed', 'submitted_at',
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.get_username()


class PracticeSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    course_name = serializers.CharField(source='course.name', read_only=True)
    learning_class_id = serializers.IntegerField(read_only=True)
    learning_class_name = serializers.CharField(source='learning_class.name', read_only=True)
    knowledge_point_id = serializers.IntegerField(read_only=True, allow_null=True)
    knowledge_point_title = serializers.CharField(source='knowledge_point.title', read_only=True, default='')
    catalog_path = serializers.SerializerMethodField()
    question_count = serializers.IntegerField(read_only=True, default=0)
    attempt_count = serializers.IntegerField(read_only=True, default=0)
    participant_count = serializers.IntegerField(read_only=True, default=0)
    my_attempt_count = serializers.SerializerMethodField()
    my_latest_attempt = serializers.SerializerMethodField()
    can_attempt = serializers.SerializerMethodField()
    max_attempts = serializers.SerializerMethodField()

    class Meta:
        model = Practice
        fields = (
            'id', 'course_id', 'course_name', 'learning_class_id', 'learning_class_name',
            'knowledge_point_id', 'knowledge_point_title', 'catalog_path', 'title', 'instructions',
            'pass_score', 'max_attempts', 'due_at', 'status', 'created_at', 'updated_at',
            'question_count', 'attempt_count', 'participant_count', 'my_attempt_count',
            'my_latest_attempt', 'can_attempt',
        )

    def get_catalog_path(self, obj):
        return catalog_path_data(obj.knowledge_point)

    def get_max_attempts(self, obj):
        return 0

    def _student_attempts(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return []
        cache = getattr(obj, '_student_attempt_cache', None)
        if cache is None:
            prefetched = getattr(obj, '_student_attempt_prefetch', None)
            cache = prefetched if prefetched is not None else list(
                obj.attempts.select_related(
                    'student', 'student__account_profile',
                ).filter(student=request.user).order_by('-attempt_number')
            )
            obj._student_attempt_cache = cache
        return cache

    def get_my_attempt_count(self, obj):
        return len(self._student_attempts(obj))

    def get_my_latest_attempt(self, obj):
        attempts = self._student_attempts(obj)
        return AttemptSerializer(attempts[0]).data if attempts else None

    def get_can_attempt(self, obj):
        request = self.context.get('request')
        if not request or role_for(request.user) != 'student':
            return False
        attempts = self._student_attempts(obj)
        question_count = getattr(obj, 'question_count', None)
        has_questions = question_count > 0 if question_count is not None else obj.questions.exists()
        return (
            obj.status == Practice.Status.PUBLISHED
            and (obj.due_at is None or obj.due_at > timezone.now())
            and not any(attempt.passed for attempt in attempts)
            and has_questions
        )


class PracticeWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Practice
        fields = (
            'course', 'learning_class', 'knowledge_point', 'title', 'instructions',
            'pass_score', 'max_attempts', 'due_at', 'status',
        )

    def validate(self, attrs):
        # 作答次数在全站统一为不限；保留字段仅用于兼容旧客户端和历史数据。
        attrs['max_attempts'] = 0
        request = self.context['request']
        course = attrs.get('course', getattr(self.instance, 'course', None))
        learning_class = attrs.get('learning_class', getattr(self.instance, 'learning_class', None))
        knowledge_point = attrs.get('knowledge_point', getattr(self.instance, 'knowledge_point', None))
        status = attrs.get('status', getattr(self.instance, 'status', Practice.Status.DRAFT))
        due_at = attrs.get('due_at', getattr(self.instance, 'due_at', None))
        if not course or not manageable_courses(request.user).filter(pk=course.pk).exists():
            raise serializers.ValidationError({'course': ['课程不存在或无权管理']})
        if not learning_class or not CourseClass.objects.filter(
            course=course, learning_class=learning_class, learning_class__is_active=True,
        ).exists():
            raise serializers.ValidationError({'learning_class': ['班级未绑定到该课程或已停用']})
        if knowledge_point and not KnowledgePoint.objects.filter(
            pk=knowledge_point.pk, course=course,
        ).exists():
            raise serializers.ValidationError({'knowledge_point': ['知识点不属于该课程']})
        if self.instance:
            allowed_transitions = {
                Practice.Status.DRAFT: {
                    Practice.Status.DRAFT, Practice.Status.PUBLISHED, Practice.Status.CLOSED,
                },
                Practice.Status.PUBLISHED: {
                    Practice.Status.PUBLISHED, Practice.Status.CLOSED,
                },
                Practice.Status.CLOSED: {Practice.Status.CLOSED},
            }
            if status not in allowed_transitions[self.instance.status]:
                raise serializers.ValidationError({'status': ['不允许执行该状态变更']})
        if self.instance and self.instance.attempts.exists():
            locked_fields = {
                'course': self.instance.course_id,
                'learning_class': self.instance.learning_class_id,
                'knowledge_point': self.instance.knowledge_point_id,
                'pass_score': self.instance.pass_score,
            }
            for field, current in locked_fields.items():
                if field not in attrs:
                    continue
                candidate = attrs[field]
                candidate = candidate.pk if hasattr(candidate, 'pk') else candidate
                if candidate != current:
                    raise serializers.ValidationError({
                        field: ['已有学生作答，不能修改课程归属、知识点或及格规则'],
                    })
        if status == Practice.Status.PUBLISHED:
            if not knowledge_point:
                raise serializers.ValidationError({'knowledge_point': ['发布练习前请选择三级知识点']})
            if not knowledge_point.task_id:
                raise serializers.ValidationError({'knowledge_point': ['请选择课程三级目录中的知识点']})
            if not knowledge_point.is_published:
                raise serializers.ValidationError({'knowledge_point': ['只能关联已发布的三级知识点']})
            if self.instance is None:
                raise serializers.ValidationError({'status': ['请先保存草稿并配置题目，再发布练习']})
            if not self.instance.questions.exists():
                raise serializers.ValidationError({'status': ['至少配置一道有效题目后才能发布练习']})
        if (
            status == Practice.Status.PUBLISHED and due_at and due_at <= timezone.now()
            and (self.instance is None or 'due_at' in attrs or 'status' in attrs)
        ):
            raise serializers.ValidationError({'due_at': ['发布练习的截止时间必须晚于当前时间']})
        return attrs


class OutputRulesSerializer(serializers.Serializer):
    ignore_case = serializers.BooleanField(required=False)
    collapse_whitespace = serializers.BooleanField(required=False)
    # Advisory only. These indices are never used for grading or shown to students.
    preview_failed = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=20), max_length=20, required=False,
    )
    preview_pending = serializers.BooleanField(required=False)
    float_tolerance = serializers.DecimalField(
        max_digits=16, decimal_places=12, required=False,
    )

    def validate_float_tolerance(self, value):
        if value <= 0:
            raise serializers.ValidationError('允许的绝对误差必须大于 0')
        return format(value.normalize(), 'f')


def validate_question_payload(attrs, instance=None):
    question_type = attrs.get('question_type', getattr(instance, 'question_type', None))
    options = attrs.get('options', getattr(instance, 'options', []))
    correct_answer = attrs.get('correct_answer', getattr(instance, 'correct_answer', ''))
    answer_config = attrs.get('answer_config', getattr(instance, 'answer_config', {}))
    test_cases = attrs.get('test_cases', getattr(instance, 'test_cases', []))
    starter_code = attrs.get('starter_code', getattr(instance, 'starter_code', ''))
    if not isinstance(answer_config, dict):
        raise serializers.ValidationError({'answer_config': ['判分配置格式不正确']})
    if question_type == 'true_false':
        attrs['options'] = ['正确', '错误']
        if correct_answer not in {'正确', '错误'}:
            raise serializers.ValidationError({'correct_answer': ['判断题答案必须是“正确”或“错误”']})
        attrs.update(answer_config={}, test_cases=[], programming_language='', starter_code='')
    elif question_type in {'single_choice', 'multiple_choice'}:
        if not isinstance(options, list) or not 2 <= len(options) <= 8:
            raise serializers.ValidationError({'options': ['选择题需要 2 至 8 个选项']})
        cleaned = [str(option).strip() for option in options]
        if any(not option for option in cleaned) or len(set(cleaned)) != len(cleaned):
            raise serializers.ValidationError({'options': ['选项不能为空或重复']})
        attrs['options'] = cleaned
        if question_type == 'single_choice':
            if correct_answer not in cleaned:
                raise serializers.ValidationError({'correct_answer': ['正确答案必须是已有选项']})
            attrs['answer_config'] = {}
        else:
            answers = answer_config.get('accepted_answers', [])
            if not isinstance(answers, list) or len(answers) < 2:
                raise serializers.ValidationError({'answer_config': ['多选题至少需要两个正确选项']})
            answers = [str(item).strip() for item in answers]
            if len(set(answers)) != len(answers) or any(item not in cleaned for item in answers):
                raise serializers.ValidationError({'answer_config': ['正确选项必须唯一且来自已有选项']})
            attrs['answer_config'] = {'accepted_answers': answers}
            attrs['correct_answer'] = ''
        attrs.update(test_cases=[], programming_language='', starter_code='')
    elif question_type in {'fill_blank', 'short_answer'}:
        answers = answer_config.get('accepted_answers', [])
        if not isinstance(answers, list):
            raise serializers.ValidationError({'answer_config': ['参考答案必须是列表']})
        strict_code = bool(answer_config.get('strict_code', False))
        if strict_code:
            if len(answers) != 1 or not str(answers[0]).strip():
                raise serializers.ValidationError({
                    'answer_config': ['代码答案模式必须填写一份完整标准代码'],
                })
            if len(str(answers[0])) > 20000:
                raise serializers.ValidationError({'answer_config': ['标准代码不能超过 20000 字符']})
            cleaned = [str(answers[0])]
        else:
            cleaned = [str(item).strip() for item in answers if str(item).strip()]
        if not cleaned:
            raise serializers.ValidationError({'answer_config': ['至少需要一个参考答案']})
        attrs.update(
            options=[], correct_answer='', test_cases=[], programming_language='', starter_code='',
            answer_config={
                'accepted_answers': list(dict.fromkeys(cleaned)),
                'case_sensitive': True if strict_code else bool(answer_config.get('case_sensitive', False)),
                'strict_code': strict_code,
            },
        )
    elif question_type == 'programming':
        if not isinstance(test_cases, list) or len(test_cases) > 20:
            raise serializers.ValidationError({'test_cases': ['编程题最多配置 20 个测试用例']})
        cleaned_cases = []
        for index, case in enumerate(test_cases, start=1):
            if not isinstance(case, dict):
                raise serializers.ValidationError({'test_cases': [f'第 {index} 个测试用例格式不正确']})
            stdin = str(case.get('input', ''))
            expected = str(case.get('expected_output', ''))
            if len(stdin) > 10000:
                raise serializers.ValidationError({'test_cases': [f'第 {index} 个用例输入超过 10000 个字符']})
            limit = settings.CODE_EXECUTOR_MAX_OUTPUT_CHARS
            if len(expected.removesuffix('\n')) > limit:
                raise serializers.ValidationError({'test_cases': [f'第 {index} 个用例期望输出超过 {limit} 个字符']})
            cleaned_cases.append({
                'input': stdin, 'expected_output': expected,
                'is_hidden': bool(case.get('is_hidden', False)),
            })
        starter_text = str(starter_code or '')
        if len(starter_text) > settings.CODE_EXECUTOR_MAX_SOURCE_CHARS:
            raise serializers.ValidationError({'starter_code': ['初始代码模板长度超过限制']})
        rules = OutputRulesSerializer(data=answer_config)
        if not rules.is_valid():
            raise serializers.ValidationError({'answer_config': rules.errors})
        if (instance and 'answer_config' not in attrs and cleaned_cases != instance.test_cases
                and rules.validated_data.get('preview_failed')):
            rules.validated_data['preview_pending'] = True
        if rules.validated_data.get('preview_pending'):
            rules.validated_data.pop('preview_failed', None)
        else:
            rules.validated_data.pop('preview_pending', None)
        effective_case_count = len(cleaned_cases) or 1
        if 'preview_failed' in rules.validated_data:
            rules.validated_data['preview_failed'] = sorted({
                n for n in rules.validated_data['preview_failed'] if n <= effective_case_count
            })
            if not rules.validated_data['preview_failed']:
                rules.validated_data.pop('preview_failed')
        attrs.update(
            options=[], correct_answer='', answer_config=rules.validated_data, test_cases=cleaned_cases,
            programming_language='python', starter_code=starter_text,
        )
    else:
        raise serializers.ValidationError({'question_type': ['不支持的题型']})
    return attrs


class QuestionSerializer(serializers.ModelSerializer):
    practice_id = serializers.IntegerField(read_only=True)
    starter_code = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, default='',
    )
    datasets = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = (
            'id', 'practice_id', 'question_type', 'prompt', 'options',
            'correct_answer', 'answer_config', 'test_cases', 'programming_language',
            'starter_code', 'datasets', 'explanation', 'points', 'order',
        )
        read_only_fields = ('practice_id',)

    def get_datasets(self, obj):
        if obj.question_type != Question.Type.PROGRAMMING or not obj.pk:
            return []
        datasets_map = self.context.get('datasets_map')
        if datasets_map is not None:
            return datasets_map.get(obj.pk, [])
        return datasets_map_for_questions(ProgrammingDataset.OwnerType.PRACTICE, [obj.pk]).get(obj.pk, [])

    def validate(self, attrs):
        return validate_question_payload(attrs, self.instance)


class StudentQuestionSerializer(serializers.ModelSerializer):
    answer_format = serializers.SerializerMethodField()
    datasets = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = (
            'id', 'question_type', 'prompt', 'options', 'programming_language',
            'starter_code', 'datasets', 'answer_format', 'points', 'order',
        )

    def get_answer_format(self, obj):
        return 'code' if obj.answer_config.get('strict_code', False) else 'text'

    def get_datasets(self, obj):
        if obj.question_type != Question.Type.PROGRAMMING or not obj.pk:
            return []
        datasets_map = self.context.get('datasets_map')
        if datasets_map is not None:
            return datasets_map.get(obj.pk, [])
        return datasets_map_for_questions(ProgrammingDataset.OwnerType.PRACTICE, [obj.pk]).get(obj.pk, [])


class RunCodeSerializer(serializers.Serializer):
    source = serializers.CharField(trim_whitespace=False)
    stdin = serializers.CharField(
        required=False, default='', allow_blank=True, trim_whitespace=False, max_length=10000,
    )

    def validate_source(self, value):
        if not value.strip():
            raise serializers.ValidationError('请输入 Python 代码')
        if len(value) > settings.CODE_EXECUTOR_MAX_SOURCE_CHARS:
            raise serializers.ValidationError('代码长度超过限制')
        return value


class ProgrammingPreviewSerializer(RunCodeSerializer):
    test_cases = serializers.ListField(
        child=serializers.DictField(), required=False, default=list, max_length=20,
    )
    answer_config = serializers.DictField(required=False, default=dict)
    owner_type = serializers.ChoiceField(
        choices=ProgrammingDataset.OwnerType.values, required=False, allow_blank=True,
    )
    question_id = serializers.IntegerField(required=False, min_value=1, allow_null=True)

    def validate(self, attrs):
        owner_type = attrs.pop('owner_type', '')
        question_id = attrs.pop('question_id', None)
        cleaned = validate_question_payload({**attrs, 'question_type': 'programming'})
        cleaned['owner_type'] = owner_type
        cleaned['question_id'] = question_id
        return cleaned


class AttemptSubmitSerializer(serializers.Serializer):
    answers = serializers.DictField(allow_empty=True)

    def validate_answers(self, value):
        for key, answer in value.items():
            if not isinstance(key, str) or not isinstance(answer, (str, list)):
                raise serializers.ValidationError('作答格式不正确')
            if isinstance(answer, list) and any(not isinstance(item, str) for item in answer):
                raise serializers.ValidationError('多选答案格式不正确')
        return value
