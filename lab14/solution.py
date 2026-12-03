class BankAccount:
    def __init__(self):
        self.balance = 0

    def validate(self, amount):
        if type(amount) is not int or amount <= 0:
            raise ValueError('Сумма должна быть положительным целым числом')

    def deposit(self, amount):
        self.validate(amount)
        self.balance += amount

    def withdraw(self, amount):
        self.validate(amount)
        if amount > 100000:
            raise ValueError("Превышен лимит снятия")
        if amount > self.balance:
            raise ValueError('Недостаточно средств')
        self.balance -= amount


def main():
    account = BankAccount()
    while True:
        print('\n1. Баланс  2. Пополнение  3. Снятие  0. Выход')
        choice = input('Выбор: ')
        try:
            if choice == '0':
                break
            elif choice == '1':
                print(f'Баланс: {account.balance} тг')
            elif choice in ('2', '3'):
                amount = int(input('Сумма: '))
                if choice == '2':
                    account.deposit(amount)
                else:
                    account.withdraw(amount)
                print(f'Баланс: {account.balance} тг')
            else:
                print('Неизвестная команда')
        except ValueError as error:
            print('Ошибка:', error)


if __name__ == '__main__':
    main()
