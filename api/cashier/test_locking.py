"""
Payments and the cash-up at the same moment, each on its own database connection.

Every cash entry must be counted exactly once: by the shift that is being closed, or by the next one.
"""
import threading
import time
from decimal import Decimal

from django.db import connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from accounts.models import User
from branches.models import Branch
from catalogue.models import PriceList
from customers.models import Customer
from orders.models import Order, Payment
from orders.payments import record_payment
from .models import Shift
from .report import shift_report

D = Decimal


class ShiftLockTests(TransactionTestCase):
    serialized_rollback = True  # keep what the migrations created for the tests that run after this one

    def setUp(self):
        self.branch = Branch.objects.create(name='Dubai Marina', code='DXB1')
        self.user = User.objects.create_user(email='cashier@shop.com', password='S3cure-pass!', full_name='Cashier')
        self.customer = Customer.objects.create(name='Fatima', phone='+971501234567', branch=self.branch)
        self.price_list = PriceList.objects.create(name='Walk-in', is_default=True)

    def order(self, number):
        return Order.objects.create(number=number, branch=self.branch, customer=self.customer,
                                    price_list=self.price_list, ready_by=timezone.now(), subtotal=D('50'),
                                    total=D('50'), vat_amount=D('2.38'), created_by=self.user)

    def together(self, *jobs):
        """Runs each job in its own thread (so its own database connection); returns their results in order."""
        results, errors = [None] * len(jobs), []

        def run(index, job):
            try:
                results[index] = job()
            except Exception as error:  # the assert below shows it
                errors.append(repr(error))
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=(index, job)) for index, job in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(errors, [])
        return results

    def pay(self, order, *, before=lambda: None, inside=lambda: None):
        def job():
            before()
            with transaction.atomic():
                payment = record_payment(order, D('10'), Order.PaymentMethod.CASH, self.user)
                inside()
            return payment.shift_id
        return job

    def cash_up(self, shift, *, before=lambda: None, inside=lambda: None):
        """What CloseShiftView does: lock the shift, fix the expected cash, close."""
        def job():
            before()
            with transaction.atomic():
                locked = Shift.objects.select_for_update().get(pk=shift.pk)
                inside()
                locked.expected_cash = D(shift_report(locked)['expected_cash'])
                locked.counted_cash = locked.expected_cash
                locked.closed_at = timezone.now()
                locked.save()
            return locked.expected_cash
        return job

    def test_two_first_cash_payments_share_one_shift(self):
        start = threading.Barrier(2, timeout=10)
        first, second = self.together(self.pay(self.order('T-1'), before=start.wait),
                                      self.pay(self.order('T-2'), before=start.wait))
        self.assertEqual(first, second)
        shift = Shift.objects.get()  # one shift, both payments
        self.assertEqual(shift_report(shift)['cash_taken'], '20.00')

    def test_cash_up_counts_a_payment_already_being_recorded(self):
        shift = Shift.objects.create(branch=self.branch, opened_by=self.user, opening_float=D('0'))
        holding = threading.Event()

        def hold():  # the payment has the shift locked; the cash-up starts now and has to wait
            holding.set()
            time.sleep(1)

        paid_into, expected = self.together(self.pay(self.order('T-1'), inside=hold),
                                            self.cash_up(shift, before=lambda: holding.wait(10)))
        self.assertEqual((paid_into, expected), (shift.pk, D('10.00')))
        self.assertEqual(Shift.objects.count(), 1)

    def test_payment_after_a_cash_up_in_progress_goes_to_a_new_shift(self):
        shift = Shift.objects.create(branch=self.branch, opened_by=self.user, opening_float=D('0'))
        holding = threading.Event()

        def hold():  # the cash-up has the shift locked; the payment starts now and has to wait
            holding.set()
            time.sleep(1)

        expected, paid_into = self.together(self.cash_up(shift, inside=hold),
                                            self.pay(self.order('T-1'), before=lambda: holding.wait(10)))
        self.assertEqual(expected, D('0.00'))  # the closed shift does not have it ...
        self.assertNotEqual(paid_into, shift.pk)
        new = Shift.objects.get(closed_at__isnull=True)  # ... the next one does
        self.assertEqual((paid_into, shift_report(new)['cash_taken']), (new.pk, '10.00'))
        self.assertEqual(Payment.objects.count(), 1)
