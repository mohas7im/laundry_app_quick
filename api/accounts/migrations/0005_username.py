import re

from django.db import migrations, models
import django.db.models.functions.text

USERNAME_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{0,38}[a-z0-9]$|^[a-z0-9]$')


def fill_usernames(apps, schema_editor):
    """username = the part of the email before the @ (comfort@comfort.ae -> comfort). A clash or an
    unusable name is skipped: that user keeps logging in with their email. Emails and passwords are untouched."""
    User = apps.get_model('accounts', 'User')
    taken = set(User.objects.exclude(username='').values_list('username', flat=True))
    for user in User.objects.filter(username='').order_by('date_joined', 'pk'):
        name = (user.email or '').split('@')[0].strip().lower()
        if not USERNAME_RE.match(name) or name in taken:
            continue
        user.username = name
        user.save(update_fields=['username'])
        taken.add(name)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0004_owner_email_verify_and_codes'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='username',
            field=models.CharField(blank=True, db_default='', default='', max_length=40),
        ),
        migrations.RemoveConstraint(model_name='user', name='users_email_lower_uq'),
        migrations.AlterField(
            model_name='user',
            name='email',
            field=models.EmailField(blank=True, db_default='', default='', max_length=254),
        ),
        migrations.RunPython(fill_usernames, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower('email'), condition=models.Q(('email', ''), _negated=True),
                name='users_email_lower_uq'),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower('username'), condition=models.Q(('username', ''), _negated=True),
                name='users_username_lower_uq'),
        ),
    ]
