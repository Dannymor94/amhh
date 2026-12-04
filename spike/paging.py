"""Bounded deterministic pages; callers scope queries before pagination."""
from django.core.paginator import Paginator

def page_rows(queryset, limit, number):
    page=Paginator(queryset,limit).get_page(number)
    return list(page.object_list), {
        'number':page.number,'total':page.paginator.num_pages,
        'previous':page.previous_page_number() if page.has_previous() else None,
        'next':page.next_page_number() if page.has_next() else None,
    }
