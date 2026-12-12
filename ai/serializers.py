from rest_framework import serializers

from accounts.services import role_for
from courses.models import KnowledgePoint
from courses.selectors import visible_courses
from practice.models import Attempt
from .models import AIInteraction, TutoringFollowUp, WrongQuestionTutoring


class CourseQuestionSerializer(serializers.Serializer):
    course_id = serializers.IntegerField(required=False, allow_null=True)
    knowledge_point_id = serializers.IntegerField(required=False, allow_null=True)
    question = serializers.CharField(max_length=1000, trim_whitespace=True)

    def validate(self, attrs):
        user = self.context['request'].user
        course_id = attrs.get('course_id')
        course = visible_courses(user).filter(pk=course_id).first() if course_id else None
        if course_id and not course:
            raise serializers.ValidationError({'course_id': ['课程不存在或无权访问']})
        point_id = attrs.get('knowledge_point_id')
        point = None
        if point_id:
            if not course:
                raise serializers.ValidationError({'knowledge_point_id': ['选择知识点前请先选择课程']})
            queryset = KnowledgePoint.objects.filter(pk=point_id, course=course)
            if role_for(user) == 'student':
                queryset = queryset.filter(is_published=True)
            point = queryset.first()
            if not point:
                raise serializers.ValidationError({'knowledge_point_id': ['知识点不存在或无权访问']})
        attrs.update(course=course, knowledge_point=point)
        return attrs


class AIInteractionSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source='course.name', read_only=True, allow_null=True)
    knowledge_point_title = serializers.CharField(source='knowledge_point.title', read_only=True, allow_null=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = AIInteraction
        fields = (
            'id', 'kind', 'status', 'status_label', 'course_id', 'course_name',
            'knowledge_point_id', 'knowledge_point_title', 'model_name', 'question', 'answer',
            'citations', 'latency_ms', 'failure_code', 'created_at', 'completed_at',
        )


class WrongQuestionTutoringRequestSerializer(serializers.Serializer):
    attempt_id = serializers.IntegerField(min_value=1)

    def validate_attempt_id(self, value):
        request = self.context['request']
        if role_for(request.user) != 'student':
            raise serializers.ValidationError('仅学生可以生成错题辅导')
        attempt = Attempt.objects.select_related(
            'practice__course', 'practice__knowledge_point', 'student',
        ).filter(pk=value, student=request.user).first()
        if not attempt:
            raise serializers.ValidationError('作答记录不存在或无权访问')
        if not any(not item.get('correct') for item in attempt.result_details):
            raise serializers.ValidationError('本次作答没有错题')
        self.context['attempt'] = attempt
        return value


class WrongQuestionTutoringSerializer(serializers.ModelSerializer):
    practice_title = serializers.CharField(source='practice.title', read_only=True)
    course_name = serializers.CharField(source='course.name', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = WrongQuestionTutoring
        fields = (
            'id', 'attempt_id', 'practice_id', 'practice_title', 'course_id', 'course_name',
            'knowledge_point_id', 'status', 'status_label', 'model_name',
            'wrong_question_count', 'cause_analysis', 'recommended_points',
            'generated_exercises', 'review_advice', 'citations', 'latency_ms',
            'failure_code', 'created_at', 'updated_at', 'completed_at',
        )


class TutoringFollowUpRequestSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=800, trim_whitespace=True)


class TutoringFollowUpSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = TutoringFollowUp
        fields = (
            'id', 'tutoring_id', 'status', 'status_label', 'model_name', 'question',
            'answer', 'citations', 'latency_ms', 'failure_code', 'created_at',
            'completed_at',
        )
