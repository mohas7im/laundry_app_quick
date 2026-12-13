from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from branches.models import Branch

from .models import BusinessFact
from .records import FactSerializer
from .tools import Scope, Tool, audit_tool

TOPICS = (
    'Staff count', 'Staff salaries', 'Main costs', 'Current prices', 'Targets',
    'Biggest worries', 'Competitors', 'Delivery zones', 'B2B accounts',
)
SALT = 'assistant.confirm-fact'


def interview_keys(scope: Scope) -> dict[str, str]:
    branches = Branch.objects.filter(is_active=True)
    if scope.branch_id is not None:
        branches = branches.filter(pk=scope.branch_id)
    rents = {f'Rent ({code})': f'Monthly rent for {name}' for code, name in branches.values_list('code', 'name')}
    return {**rents, **{topic: topic for topic in TOPICS}}


def business_facts(scope: Scope) -> dict:
    keys = interview_keys(scope)
    rows = {fact.key: fact for fact in BusinessFact.objects.filter(key__in=keys)}
    return {
        'missing': {key: label for key, label in keys.items() if key not in rows},
        'saved': {key: {'label': keys[key], 'value': row.value, 'source': row.source,
                        'effective_date': row.effective_date.isoformat()} for key, row in rows.items()},
    }


def fact_revision(fact: BusinessFact | None) -> list[int] | None:
    return [fact.pk, len(fact.history)] if fact else None


def propose_fact(user, scope: Scope, key: str, value: str) -> dict:
    keys = interview_keys(scope)
    if key not in keys:
        raise ValidationError('Use an exact key from the business facts tool.')
    fact = BusinessFact.objects.filter(key=key).first()
    fields = {'key': key, 'value': value.strip(), 'source': 'owner',
              'effective_date': timezone.localdate().isoformat()}
    token = signing.dumps({'user': str(user.pk), 'revision': fact_revision(fact), 'fields': fields},
                          salt=SALT, compress=True)
    return {'key': key, 'label': keys[key], 'value': fields['value'], 'confirmation': token}


@transaction.atomic
def confirm_fact(user, token: str) -> BusinessFact:
    try:
        proposal = signing.loads(token, salt=SALT, max_age=600)
    except signing.BadSignature as exc:
        raise ValidationError('This confirmation expired. Ask again to review the fact.') from exc
    if proposal['user'] != str(user.pk):
        raise ValidationError('This confirmation belongs to a different owner.')
    fields = proposal['fields']
    key = fields['key']
    facts = BusinessFact.objects.select_for_update()
    if proposal['revision'] is None:
        fact, created = facts.get_or_create(key=key, defaults={k: v for k, v in fields.items() if k != 'key'})
        if created:
            return fact
    else:
        fact = facts.filter(key=key).first()
    if fact and all(str(getattr(fact, field)) == value for field, value in fields.items()):
        return fact
    if fact_revision(fact) != proposal['revision']:
        raise ValidationError('This fact changed since you reviewed it. Ask again or edit it in Facts.')
    serializer = FactSerializer(fact, data=fields)
    serializer.is_valid(raise_exception=True)
    return serializer.save()


FACT_TOOLS = {
    'business_facts': Tool(business_facts, 'Read owner-entered interview facts and the exact keys still missing.', {}),
    'propose_business_fact': Tool(propose_fact, 'Prepare an owner-supplied fact for confirmation on screen. '
                                 'Does not save the fact. Use the exact key from business_facts.', {
                                     'key': {'type': 'string', 'maxLength': 100},
                                     'value': {'type': 'string', 'maxLength': 500},
                                 }),
}


def run_fact_tool(name: str, args: dict, user, scope: Scope) -> dict:
    outcome = 'invalid'
    summary = {}
    try:
        FACT_TOOLS[name].validate(args)
        summary = FACT_TOOLS[name].summary(args)
        outcome = 'failed'
        result = business_facts(scope) if name == 'business_facts' else propose_fact(user, scope, **args)
        outcome = 'ok'
        return result
    except ValidationError:
        outcome = 'invalid'
        raise
    finally:
        audit_tool(name, user, scope, outcome, summary)
