from django.core.paginator import EmptyPage, Paginator

from .api import error, success


def paginated_response(request, queryset, serializer_class, *, default_size=20, max_size=100,
                       serializer_context=None):
    try:
        page_number = int(request.query_params.get('page', 1))
        page_size = int(request.query_params.get('page_size', default_size))
    except (TypeError, ValueError):
        return error(request, 'invalid_page', '分页参数必须是整数')
    if page_number < 1 or page_size < 1 or page_size > max_size:
        return error(request, 'invalid_page', f'页码必须大于 0，每页最多 {max_size} 条')

    paginator = Paginator(queryset, page_size)
    try:
        page = paginator.page(page_number)
    except EmptyPage:
        return error(request, 'invalid_page', '请求的页码不存在', status=404)
    return success(request, {
        'items': serializer_class(
            page.object_list, many=True, context=serializer_context or {},
        ).data,
        'count': paginator.count,
        'page': page.number,
        'pages': paginator.num_pages,
        'page_size': page_size,
    })
