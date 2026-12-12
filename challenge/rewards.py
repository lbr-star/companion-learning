def best_rewards(attempts):
    """Sum each student's best reward per level, preserving attempt details."""
    best = {}
    for attempt in attempts:
        key = (attempt.student_id, attempt.publication_id, attempt.level_id)
        stars, points = best.get(key, (0, 0))
        best[key] = (max(stars, attempt.stars), max(points, attempt.points_earned))
    return {
        'stars': sum(item[0] for item in best.values()),
        'points': sum(item[1] for item in best.values()),
    }
