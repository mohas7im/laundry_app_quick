from __future__ import annotations

from typing import TYPE_CHECKING

from catalogue.models import Price, PriceList, Service
from reports.queries import money

from .pages import page

if TYPE_CHECKING:
    from .tools import Metrics


def price_row(price: Price) -> dict:
    return {'price_list_id': str(price.price_list_id), 'price_list': price.price_list.name,
            'item': price.item.name, 'service': price.service.name, 'pricing_type': price.item.pricing_type.code,
            'available': price.price_list.is_active and price.item.is_active and price.service.is_active,
            'price': money(price.price), 'express_price': str(price.express_price) if price.express_price is not None else None,
            'minimum_price': str(price.min_price) if price.min_price is not None else None, 'extra_days': price.extra_days}


def price_list(metrics: Metrics, price_list_id: str | None = None, query: str | None = None,
               section: str = 'prices', page_number: int = 1) -> dict:
    # Catalogue records are organization-wide and have no branch field.
    lists = PriceList.objects.order_by('-is_default', 'name', 'pk')
    if section == 'lists':
        return page(lists, page_number, lambda row: {'id': str(row.pk), 'name': row.name, 'default': row.is_default,
                                                   'active': row.is_active})
    prices = Price.objects.select_related('price_list', 'item__pricing_type', 'service')
    if price_list_id:
        prices = prices.filter(price_list_id=price_list_id)
    if query:
        prices = prices.filter(item__name__icontains=query.strip())
    return {'currency': 'AED', 'vat_inclusive': True, **page(
        prices.order_by('-price_list__is_default', 'price_list__name', 'item__name', 'service__name', 'pk'),
        page_number, price_row)}


def services(metrics: Metrics, page_number: int = 1) -> dict:
    return page(Service.objects.order_by('sort_order', 'name', 'pk'), page_number,
                lambda row: {'id': str(row.pk), 'name': row.name, 'ready_days': row.ready_days, 'active': row.is_active})
