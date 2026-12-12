from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import AccountProfile


class TeacherRegistrationSerializer(serializers.Serializer):
    username = serializers.CharField(
        max_length=150,
        validators=[UnicodeUsernameValidator()],
    )
    display_name = serializers.CharField(max_length=150)
    teacher_number = serializers.CharField(max_length=32)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_username(self, value):
        value = value.strip()
        if get_user_model().objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('该用户名已被使用')
        return value

    def validate_teacher_number(self, value):
        value = value.strip()
        if AccountProfile.objects.filter(teacher_number=value).exists():
            raise serializers.ValidationError('该工号已被使用')
        return value

    def validate(self, attrs):
        candidate = get_user_model()(
            username=attrs['username'],
            first_name=attrs['display_name'].strip(),
        )
        try:
            password_validation.validate_password(attrs['password'], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': list(exc.messages)}) from exc
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_current_password(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('当前密码不正确')
        return value

    def validate_new_password(self, value):
        user = self.context['request'].user
        profile = getattr(user, 'account_profile', None)
        if profile and profile.role == AccountProfile.Role.STUDENT:
            return value
        try:
            password_validation.validate_password(value, user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value


class TeacherSummarySerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source='user_id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = AccountProfile
        fields = ('id', 'username', 'display_name', 'teacher_number')

    def get_display_name(self, obj):
        return obj.user.get_full_name() or obj.user.get_username()


class TeacherApplicationSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    display_name = serializers.SerializerMethodField()
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    approved_by = serializers.SerializerMethodField()

    class Meta:
        model = AccountProfile
        fields = (
            'id', 'username', 'display_name', 'teacher_number', 'status',
            'status_label', 'created_at', 'approved_at', 'approved_by',
        )

    def get_display_name(self, obj):
        return obj.user.get_full_name() or obj.user.get_username()

    def get_approved_by(self, obj):
        if not obj.approved_by:
            return None
        return obj.approved_by.get_full_name() or obj.approved_by.get_username()


class TeacherPasswordResetSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_new_password(self, value):
        try:
            password_validation.validate_password(value, self.context['profile'].user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value



class MiniLoginSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=256, trim_whitespace=True)


class MiniBindSerializer(serializers.Serializer):
    bind_ticket = serializers.CharField(max_length=2048)
    username = serializers.CharField(max_length=150, trim_whitespace=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
