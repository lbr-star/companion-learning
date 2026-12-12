from dataclasses import dataclass


@dataclass(frozen=True)
class BadgeDefinition:
    code: str
    title: str
    category: str
    description: str
    points: int
    icon: str
    daily: bool = False


BADGES = (
    BadgeDefinition('attendance_achiever', '出勤小达人', 'daily', '按时完成课堂签到', 5, 'attendance-achiever.png', True),
    BadgeDefinition('preview_pioneer', '预习小先锋', 'daily', '完整完成一次课前预习', 5, 'preview-pioneer.png', True),
    BadgeDefinition('inquisitive_learner', '勤学好问', 'daily', '提出一个符合规则的有效学习问题', 5, 'inquisitive-learner.png', True),
    BadgeDefinition('coding_helper', '代码小能手', 'daily', '课堂编程练习正确或修改后正确', 10, 'coding-helper.png', True),
    BadgeDefinition('preprocessing_engineer', '预处理工程师', 'challenge', '通过第一关', 5, 'preprocessing-engineer.png'),
    BadgeDefinition('feature_engineering_expert', '特征工程专家', 'challenge', '通过第二关', 5, 'feature-engineering-expert.png'),
    BadgeDefinition('algorithm_achiever', '算法小达人', 'challenge', '通过第三关', 5, 'algorithm-achiever.png'),
    BadgeDefinition('learning_companion_star', '伴学之星', 'collection', '集齐七枚基础奖章', 0, 'learning-companion-star.png'),
)

BADGE_MAP = {item.code: item for item in BADGES}
BASE_BADGE_CODES = tuple(item.code for item in BADGES if item.category != 'collection')
DAILY_BADGE_CODES = tuple(item.code for item in BADGES if item.daily)


def definition_data(item):
    return {
        'code': item.code,
        'title': item.title,
        'category': item.category,
        'description': item.description,
        'points': item.points,
        'icon': item.icon,
        'daily': item.daily,
    }

