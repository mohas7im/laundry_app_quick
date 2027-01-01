"""Reads the period out of Boss's question, and writes a plain statement without waiting for the model."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .period_report import month_end, past_dates

MONTHS = {name: number for number, names in enumerate((
    ('january', 'jan', 'ജനുവരി'), ('february', 'feb', 'ഫെബ്രുവരി'), ('march', 'mar', 'മാർച്ച്'),
    ('april', 'apr', 'ഏപ്രിൽ'), ('may', 'മെയ്'), ('june', 'jun', 'ജൂൺ'), ('july', 'jul', 'ജൂലൈ'),
    ('august', 'aug', 'ഓഗസ്റ്റ്'), ('september', 'sept', 'sep', 'സെപ്റ്റംബർ'), ('october', 'oct', 'ഒക്ടോബർ'),
    ('november', 'nov', 'നവംബർ'), ('december', 'dec', 'ഡിസംബർ')), 1) for name in names}
PHRASES = (
    (('yesterday', "yesterday's", 'ഇന്നലെ', 'ഇന്നലത്തെ'), 'yesterday'),
    (('last week', 'previous week', "last week's", 'കഴിഞ്ഞ ആഴ്ച'), 'last_week'),
    (('last month', 'previous month', "last month's", 'കഴിഞ്ഞ മാസം', 'കഴിഞ്ഞ മാസത്തെ'), 'last_month'),
    (('this month', "this month's", 'ഈ മാസം', 'ഈ മാസത്തെ'), 'this_month'),
)
ASKS = {'statement', 'statements', 'report', 'reports', 'summary', 'sales', 'sale', 'closing', 'account', 'accounts',
        'revenue', 'income', 'turnover', 'സ്റ്റേറ്റ്മെന്റ്', 'റിപ്പോർട്ട്', 'സെയിൽസ്', 'കണക്ക്'}
FILLERS = {'the', 'a', 'full', 'complete', 'whole', 'total', 'detailed', 'for', 'of', 'in', 'on', 'give', 'show', 'send',
           'get', 'me', 'my', 'our', 'please', 'pls', 'plz', 'i', 'need', 'want', 'monthly', 'month', 'daily', 'weekly',
           'and', 'business', 'shop', 'laundry', 'comfort', 'hi', 'hello', 'hey', 'can', 'you', 'what', 'is', 'was',
           'were', 'how', 'much'}


def _words(question: str) -> list[str]:
    return re.sub(r"[^\w\s'\u0D00-\u0D7F\u200c\u200d]", ' ', question.lower().replace('’', "'")).split()


def find_period(question: str, today: date) -> tuple[date, date, set[str]] | None:
    """(first day, last day, the other words), or None when there is no single clear period."""
    words = _words(question)
    line = f" {' '.join(words)} "
    found = []
    for phrases, period in PHRASES:
        for phrase in sorted(phrases, key=len, reverse=True):
            if f' {phrase} ' in line:
                line = line.replace(f' {phrase} ', ' ')
                found.append((today.replace(day=1), today) if period == 'this_month' else past_dates(period, today))
                break
    rest = line.split()
    named = [word.removesuffix("'s") for word in rest if word.removesuffix("'s") in MONTHS]
    # "may" and "mar" are also ordinary words: a month only next to a request or a year.
    named = [word for word in named if word != 'may' or set(rest) & (ASKS | {'in', 'for', 'of'})]
    years = [int(word) for word in rest if re.fullmatch(r'20\d\d', word)]
    others = [word for word in rest if word.removesuffix("'s") not in named and not re.fullmatch(r'20\d\d', word)]
    if any(word.isdigit() or re.fullmatch(r'\d+(st|nd|rd|th)', word) for word in others) or len(years) > 1:
        return None  # a day of the month or a range: the model reads those
    if named:
        month = MONTHS[named[0]]
        first = date(years[0] if years else today.year, month, 1)
        if not years and first > today:
            first = first.replace(year=today.year - 1)
        found.append((first, min(month_end(first), today)))
    if not found and 'monthly' in others and set(others) & ASKS:
        # "Monthly statement": in the first week of a month he means the month that just closed.
        found.append(past_dates('last_month', today) if today.day <= 7 else (today.replace(day=1), today))
    if len(found) != 1 or len(named) > 1 or found[0][0] > today:
        return None
    return *found[0], set(others)


def statement_period(question: str, today: date) -> tuple[date, date] | None:
    """The period when the whole question is only "give me the statement of ..."."""
    found = find_period(question, today)
    if found is None:
        return None
    first, last, others = found
    return (first, last) if others & ASKS and others <= ASKS | FILLERS else None


def aed(value: str) -> str:
    return f'AED {Decimal(value):,.2f}'


def _day(value: str) -> str:
    day = date.fromisoformat(value)
    return f'{day.day} {day:%b}'


def label(first: date, last: date) -> str:
    if first == last:
        return f'{first:%A} {first.day} {first:%B %Y}'
    if first.day == 1 and last == month_end(first):
        return f'{first:%B %Y}'
    return f'{first.day} {first:%b} to {last.day} {last:%b %Y}'


def spoken_statement(report: dict) -> str:
    """The same statement in the few words Boss wants to hear. The details are on the screen."""
    title = label(date.fromisoformat(report['from']), date.fromisoformat(report['to']))
    if not report['orders']:
        return f'Boss, there are no orders in the software for {title}.'
    text = f"{title}, Boss. {aed(report['sales'])} in sales from {report['orders']} orders."
    if not Decimal(report['still_unpaid']):
        return text + ' All of it is paid.'
    return (text + f" {aed(report['paid'])} is paid, and {aed(report['still_unpaid'])} is still to collect. "
            'Shall I tell you who still has to pay?')


def write_statement(report: dict) -> tuple[str, list[dict]]:
    """(Markdown answer, screen blocks). Every figure comes from the report."""
    first, last = date.fromisoformat(report['from']), date.fromisoformat(report['to'])
    title, previous = label(first, last), report['previous']
    if not report['orders']:
        text = f'Boss, there are no orders in the software for **{title}**.'
        if report['first_order_in_software']:
            text += f" The first order here is from **{_day(report['first_order_in_software'])}**."
        return text, []
    unpaid = Decimal(report['still_unpaid']) > 0
    opening = (f"Here is your statement for **{title}**, Boss. **{aed(report['sales'])}** in sales from "
               f"**{report['orders']} order{'' if report['orders'] == 1 else 's'}**.")
    if not report['complete']:
        opening += ' It is still running, so these are the figures so far.'
    opening += (f" **{aed(report['paid'])}** of it is paid and **{aed(report['still_unpaid'])}** is still to collect."
                if unpaid else ' All of it is paid. 👏')
    if previous['usable'] and previous['sales_change_percent'] is not None:
        change = Decimal(previous['sales_change_percent'])
        opening += (f" That is **{abs(change)}% {'more' if change >= 0 else 'less'}** than "
                    f"{label(date.fromisoformat(previous['from']), date.fromisoformat(previous['to']))}.")
    received = report['money_received']
    blocks = [
        {'type': 'alert', 'tone': 'summary', 'text': opening},
        {'type': 'kpi_grid', 'items': [
            {'label': 'Sales', 'value': aed(report['sales'])},
            {'label': 'Orders', 'value': str(report['orders'])},
            {'label': 'Paid', 'value': aed(report['paid'])},
            {'label': 'Still to collect', 'value': aed(report['still_unpaid']),
             'detail': f"{report['unpaid_orders']} orders"},
            {'label': 'Average order', 'value': aed(report['average_order'])},
            {'label': 'Customers', 'value': str(report['customers']), 'detail': f"{report['new_customers']} newly registered"},
        ]}]
    if 1 < len(report['daily']) <= 31:
        blocks.append({'type': 'chart', 'kind': 'bar', 'title': 'Sales day by day', 'unit': 'AED', 'points': [
            {'label': _day(day['date']), 'value': day['sales']} for day in report['daily']]})
    if report['weekly'] and len(report['weekly']) <= 24:
        blocks.append({'type': 'table', 'title': 'Week by week', 'columns': ['Dates', 'Orders', 'Sales'], 'rows': [
            [f"{_day(week['from'])} to {_day(week['to'])}", str(week['orders']), aed(week['sales'])]
            for week in report['weekly']] + [['Total', str(report['orders']), aed(report['sales'])]]})
    if received['by_method']:
        blocks.append({'type': 'table', 'title': 'Money received on these dates', 'columns': ['How', 'Amount'], 'rows': [
            [row['method'], aed(row['amount'])] for row in received['by_method']] + [['Total', aed(received['total'])]]})
    if len(report['customer_types']) > 1:
        blocks.append({'type': 'table', 'title': 'Companies and individuals',
                       'columns': ['Customer', 'Orders', 'Sales', 'Still to collect'], 'rows': [
                           [row['type'], str(row['orders']), aed(row['sales']), aed(row['still_unpaid'])]
                           for row in report['customer_types']]})
    if report['services']:
        blocks.append({'type': 'table', 'title': 'Services, before discounts', 'columns': ['Service', 'Orders', 'Sales'], 'rows': [
            [row['name'], str(row['orders']), aed(row['sales'])] for row in report['services']]})
    owing = report['unpaid_customers']
    if owing['count']:
        more = '' if owing['count'] <= 10 else f": the largest 10 of {owing['count']}"
        blocks.append({'type': 'table', 'title': f'Who still has to pay{more}', 'columns': ['Customer', 'Orders', 'To collect'],
                       'rows': [[row['name'], str(row['orders']), aed(row['still_unpaid'])] for row in owing['largest'][:10]]})
    blocks.append({'type': 'table', 'title': 'Top customers', 'columns': ['Customer', 'Orders', 'Sales', 'Still to collect'],
                   'rows': [[row['name'], str(row['orders']), aed(row['sales']), aed(row['still_unpaid'])]
                            for row in report['top_customers']]})
    blocks.append({'type': 'table', 'title': 'Also in this period', 'columns': ['What', 'Figure'], 'rows': [
        ['Discounts given', aed(report['discounts_given'])], ['VAT inside the sales', aed(report['vat_included'])],
        ['Cancelled orders (not counted)', str(report['cancelled_orders'])],
        ['Customers who came back', str(report['returning_customers'])]]})
    began = report['first_order_in_software']
    note = 'This is sales, not profit. Rent, salaries and other costs are not in the software yet.'
    if began and began > report['from']:
        note = f'The software has orders from {_day(began)}, so earlier days are empty. ' + note
    blocks.append({'type': 'alert', 'tone': 'info', 'text': note})
    period = title if len(title) <= 40 else f'{first} to {last}'
    questions = [f'What should we improve after {period}?',
                 'Work out my profit. I will tell you the rent and salaries.']
    blocks += [{'type': 'follow_up_questions', 'items': questions}, {'type': 'data_source', 'period': title}]
    lines = [opening, '', f"- Average order: **{aed(report['average_order'])}**",
             f"- Customers: **{report['customers']}** ({report['new_customers']} newly registered in the software)",
             f"- Money received on these dates: **{aed(received['total'])}**"]
    if report['best_day'] and first != last:
        lines.append(f"- Best day: **{_day(report['best_day']['date'])}**, {aed(report['best_day']['sales'])}")
    return '\n'.join([*lines, '', note]), blocks
