import unittest
from solution import BankAccount


class BankTests(unittest.TestCase):
    def setUp(self):
        self.account = BankAccount()
        self.account.deposit(20000)

    def test_deposit(self):
        self.account.deposit(10000)
        self.assertEqual(self.account.balance, 30000)

    def test_withdraw(self):
        self.account.withdraw(5000)
        self.assertEqual(self.account.balance, 15000)

    def test_full_balance(self):
        self.account.withdraw(20000)
        self.assertEqual(self.account.balance, 0)

    def test_minimum(self):
        self.account.withdraw(1)
        self.assertEqual(self.account.balance, 19999)

    def test_invalid_amount(self):
        for amount in (0, -1, 1.5, True, '10'):
            for operation in (self.account.deposit, self.account.withdraw):
                with self.subTest(amount=amount, operation=operation.__name__):
                    with self.assertRaises(ValueError):
                        operation(amount)
                    self.assertEqual(self.account.balance, 20000)

    def test_insufficient(self):
        with self.assertRaises(ValueError):
            self.account.withdraw(20001)
        self.assertEqual(self.account.balance, 20000)

    def test_limit(self):
        self.account.deposit(200000)
        with self.assertRaises(ValueError):
            self.account.withdraw(100001)
        self.assertEqual(self.account.balance, 220000)

    def test_limit_boundary(self):
        self.account.deposit(100000)
        self.account.withdraw(100000)
        self.assertEqual(self.account.balance, 20000)


if __name__ == '__main__':
    unittest.main()
