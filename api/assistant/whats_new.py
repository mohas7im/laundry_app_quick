"""New things in the app, shown to Boss on the Assistant's first screen for a while after a release."""
from datetime import date, timedelta

SHOWN_DAYS = 21

# Newest first. `text` says what it is and where to find it; `link` is a page of the full software.
NEWS = [
    {
        'id': 'ask-for-changes-2027-01',
        'date': date(2027, 1, 1),
        'title': 'Coming next: change this app by asking me',
        'text': 'Soon you can tell me what you want in the app, Boss. I ask a few questions, show you the plan and a demo, '
                'and put it live only when you say yes. If you don’t like it, I bring the old one back. '
                'It is not ready yet. Try the sample and tell Salman if this is how you want it.',
        'link': '/boss-demo.html',
        'link_label': 'Try the sample',
    },
    {
        'id': 'talk-2027-01',
        'date': date(2027, 1, 1),
        'title': 'You can talk to me now',
        'text': 'Tap the microphone, Boss, and just speak, in English or മലയാളം. I answer aloud when you stop. '
                'Written answers also start much sooner now.',
        'link': '/owner#assistant',
        'link_label': 'Talk to me',
    },
    {
        'id': 'customer-window-2026-12',
        'date': date(2026, 12, 30),
        'title': 'Everything about a customer in one tap',
        'text': 'You asked for it, Boss. Tap the person icon next to a customer’s name to see what they still owe, '
                'how many orders they made, the total amount, their first and last order, unpaid orders and '
                'payments. You can settle their balance there too. '
                'Find it in Full software: Customers, Orders, New order and Collection.',
        'link': '/customers',
        'link_label': 'Open customers',
    },
]


def news_for(today: date) -> list[dict]:
    """The news of the last weeks, as the web app shows it."""
    return [{**item, 'date': item['date'].isoformat()} for item in NEWS
            if item['date'] <= today < item['date'] + timedelta(days=SHOWN_DAYS)]
