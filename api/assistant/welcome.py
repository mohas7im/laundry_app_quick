from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from reports.dashboard_queries import customer_counts, sales_periods

from .models import BossMemory, ToolAudit
from .order_reads import overdue_filter
from .tools import Metrics
from .whats_new import news_for

TOPICS = {
    'money': ('money_due', 'money_due_by_customer'),
    'orders': ('orders_backlog', 'find_orders', 'order_detail'),
    'sales': ('sales_summary', 'sales_trend', 'period_report'),
    'customers': ('customers_summary', 'lapsed_customers', 'top_customers', 'find_customers', 'customer_profile'),
}
TOPIC_NAMES = {'money': 'collections', 'orders': 'orders', 'sales': 'sales', 'customers': 'customers'}


def recent_topic(user, metrics: Metrics) -> str | None:
    topic_by_tool = {name: topic for topic, tools in TOPICS.items() for name in tools}
    tool = (ToolAudit.objects.filter(user=user, scope=metrics.scope.audit_scope, outcome='ok',
                                    name__in=topic_by_tool, created_at__gte=metrics.now - timedelta(days=30),
                                    created_at__lt=metrics.now)
            .order_by('-created_at', '-pk').values_list('name', flat=True).first())
    return topic_by_tool.get(tool)


def card(topic: str, title: str, detail: str, prompt: str) -> dict:
    return {'topic': topic, 'title': title, 'detail': detail, 'prompt': prompt}


def customer_card(counts: dict, day: int) -> dict:
    new, lapsed = counts['new'], counts['lapsed']
    if lapsed and (not new or day % 2):
        detail = f'{lapsed} lapsed'
        return card('customers', 'Ideas to bring back old customers', detail,
                    'Who are our lapsed customers, and what are some practical ways to win them back?')
    if new:
        return card('customers', 'How can we bring new customers back?', f'{new} new',
                    'How many customers joined this month, and how can we encourage a second visit?')
    return card('customers', 'Customer activity', 'Review recent visits',
                'How is customer activity this month, and where should we focus to bring customers back?')


def cards_for(metrics: Metrics, day: int) -> list[dict]:
    due = metrics.money_due(aging=False)
    overdue = metrics.orders.filter(overdue_filter(metrics.now)).count()
    counts = customer_counts(metrics.scope.branch_id, metrics.now)

    money = card('money', 'Money is pending. Who do I call first?', f"AED {Decimal(due['amount']):,.2f}",
                 'How much money is still pending, and who should I call first?') if due['bills'] else card(
        'money', 'Collections check', 'No unpaid bills', 'How are collections looking today?')
    late_title = 'An order is overdue. What happened?' if overdue == 1 else f'{overdue} orders are overdue. What happened?'
    orders = card('orders', late_title, f'{overdue} late',
                  'Which orders are overdue, and what does their history tell us about the delays?') if overdue else card(
        'orders', 'Orders due today', 'Review deadlines', 'Which open orders are due today, and which should we prioritize?')
    return [money, sales_card(metrics, day), orders, customer_card(counts, day)]


def sales_card(metrics: Metrics, day: int) -> dict:
    periods = sales_periods(metrics.orders, metrics.now)
    today = day % 2 == 0
    current, previous = ((periods['today'], periods['last_weekday']) if today
                         else (periods['week'], periods['last_week']))
    sales, prior_sales = Decimal(current['sales']), Decimal(previous['sales'])
    if not current['orders'] and not previous['orders']:
        comparison = 'No sales in either period'
    elif sales < prior_sales:
        comparison = 'Behind last week'
    elif sales > prior_sales:
        comparison = 'Ahead of last week'
    else:
        comparison = 'Level with last week'
    if today:
        return card('sales', 'Sales today', comparison,
                    'How do today’s sales compare with the same weekday and time last week?')
    title = 'Why is this week slower than last?' if sales < prior_sales else 'How are sales doing this week?'
    return card('sales', title, comparison,
                'How do sales compare with the same point last week, and what changed?')


def greeting_for(now: datetime) -> str:
    time_of_day = 'morning' if now.hour < 12 else 'afternoon' if now.hour < 17 else 'evening'
    return f'Good {time_of_day}, Boss.'


def welcome_for(user, metrics: Metrics) -> dict:
    day = metrics.now.date().toordinal()
    cards = cards_for(metrics, day)
    topic = (BossMemory.objects.filter(owner=user, active=True, topic__in=TOPICS)
             .values_list('topic', flat=True).first() or recent_topic(user, metrics))
    preferred = []
    if topic:
        index = next(i for i, item in enumerate(cards) if item['topic'] == topic)
        preferred.append(cards.pop(index))
    shift = day % len(cards)
    cards = preferred + cards[shift:] + cards[:shift]
    lead = cards[0]
    opening = f"Picking up on {TOPIC_NAMES[topic]}." if topic else "Here's a quick look at the shop."
    update = lead['detail']
    return {'greeting': greeting_for(metrics.now), 'small_talk': f'{opening} {update}.', 'suggestions': cards,
            'news': news_for(timezone.localtime(metrics.now).date()),
            **metrics.scope.coverage(metrics.now)}
