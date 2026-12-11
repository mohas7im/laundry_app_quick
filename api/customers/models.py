import uuid

from django.db import models


class Customer(models.Model):
    """
    A laundry customer (table `customers`). One list for the whole business:
    a customer can drop off and collect at any branch. `branch` records where
    they were registered.
    """

    class Type(models.TextChoices):
        INDIVIDUAL = 'individual', 'Individual'
        COMPANY = 'company', 'Company'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    # a person or a company (hotel, salon, …): the owner's reports split money owed by it
    # db_default: the database fills it in too, so a server still running the previous
    # version during a go-live can keep adding customers
    customer_type = models.CharField(max_length=20, choices=Type.choices, default=Type.INDIVIDUAL,
                                     db_default='individual')
    # stored normalised ("+971501234567"): the counter looks customers up by phone
    phone = models.CharField(max_length=20, unique=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    notes = models.TextField(blank=True, help_text='e.g. "No starch", "Call before delivery". '
                                                   'Saved from the counter; copied onto each new order.')
    # {"PREF_SHIRT": "boxed", "PREF_STARCH": "none"}: one value per preference list (masters/registry.py)
    preferences = models.JSONField(default=dict, blank=True)
    # their own prices (e.g. a corporate contract); items not in it use the default price list
    price_list = models.ForeignKey('catalogue.PriceList', on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='customers')
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0,
                                           help_text='Applied to every order (no approval needed).')
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='customers')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'customers'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name} ({self.phone})'
