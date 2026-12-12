from django.contrib.auth import get_user_model
from django.contrib.auth.validators import UnicodeUsernameValidator
from rest_framework import serializers

from accounts.models import AccountProfile
from accounts.services import role_for
from .models import Enrollment, LearningClass
from .selectors import manageable_classes
from .services import create_student


class LearningClassSerializer(serializers.ModelSerializer):
    owner_name = serializers.SerializerMethodField()
    owner_id = serializers.IntegerField(read_only=True)
    student_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = LearningClass
        fields = (
            'id', 'code', 'name', 'academic_year', 'owner_id', 'owner_name',
            'student_count', 'is_active',
        )

    def get_owner_name(self, obj):
        return obj.owner.get_full_name() or obj.owner.get_username()


class LearningClassWriteSerializer(serializers.ModelSerializer):
    owner_id = serializers.IntegerField(required=False)

    class Meta:
        model = LearningClass
        fields = ('code', 'name', 'academic_year', 'owner_id', 'is_active')

    def validate(self, attrs):
        request = self.context['request']
        role = role_for(request.user)
        if role == 'teacher':
            attrs['owner'] = request.user
            attrs.pop('owner_id', None)
        elif role == 'admin':
            owner_id = attrs.pop('owner_id', getattr(self.instance, 'owner_id', None))
            if owner_id is None:
                raise serializers.ValidationError({'owner_id': ['请选择负责教师']})
            profile = AccountProfile.objects.select_related('user').filter(
                user_id=owner_id,
                role=AccountProfile.Role.TEACHER,
                status=AccountProfile.Status.ACTIVE,
            ).first()
            if not profile:
                raise serializers.ValidationError({'owner_id': ['负责教师不存在或未启用']})
            attrs['owner'] = profile.user
        return attrs


class StudentSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source='user_id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    display_name = serializers.SerializerMethodField()
    classes = serializers.SerializerMethodField()
    wechat_bound = serializers.SerializerMethodField()
    wechat_bound_at = serializers.SerializerMethodField()
    wechat_last_login_at = serializers.SerializerMethodField()

    class Meta:
        model = AccountProfile
        fields = (
            'id', 'username', 'display_name', 'student_number',
            'status', 'must_change_password', 'classes', 'wechat_bound',
            'wechat_bound_at', 'wechat_last_login_at',
        )

    def get_display_name(self, obj):
        return obj.user.get_full_name() or obj.user.get_username()

    def _wechat_identity(self, obj):
        return getattr(obj.user, 'wechat_identity', None)

    def get_wechat_bound(self, obj):
        return self._wechat_identity(obj) is not None

    def get_wechat_bound_at(self, obj):
        identity = self._wechat_identity(obj)
        return identity.bound_at if identity else None

    def get_wechat_last_login_at(self, obj):
        identity = self._wechat_identity(obj)
        return identity.last_login_at if identity else None

    def get_classes(self, obj):
        prefetched = getattr(obj.user, '_visible_enrollment_prefetch', None)
        if prefetched is not None:
            enrollments = prefetched
        else:
            enrollments = obj.user.class_enrollments.select_related('learning_class').filter(
                status=Enrollment.Status.ACTIVE,
            )
        request = self.context.get('request')
        if prefetched is None and request and role_for(request.user) == 'teacher':
            enrollments = enrollments.filter(learning_class__owner=request.user)
        return [
            {'id': item.learning_class_id, 'code': item.learning_class.code, 'name': item.learning_class.name}
            for item in enrollments
        ]


class StudentCreateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    display_name = serializers.CharField(max_length=150)
    student_number = serializers.CharField(max_length=32)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    learning_class_id = serializers.IntegerField()

    def validate(self, attrs):
        request = self.context['request']
        learning_class = manageable_classes(request.user).filter(pk=attrs['learning_class_id']).first()
        if not learning_class:
            raise serializers.ValidationError({'learning_class_id': ['班级不存在或无权管理']})
        attrs['learning_class'] = learning_class
        if get_user_model().objects.filter(username__iexact=attrs['username'].strip()).exists():
            raise serializers.ValidationError({'username': ['该用户名已被使用']})
        if AccountProfile.objects.filter(student_number=attrs['student_number'].strip()).exists():
            raise serializers.ValidationError({'student_number': ['该学号已被使用']})
        attrs['username'] = attrs['username'].strip()
        attrs['display_name'] = attrs['display_name'].strip()
        attrs['student_number'] = attrs['student_number'].strip()
        return attrs

    def create(self, validated_data):
        validated_data.pop('learning_class_id')
        return create_student(**validated_data)


class StudentUpdateSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=150, required=False)
    status = serializers.ChoiceField(choices=(
        (AccountProfile.Status.ACTIVE, '已启用'),
        (AccountProfile.Status.DISABLED, '已停用'),
    ), required=False)


class StudentPasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
