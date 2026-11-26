"""Лабораторная №13: коллекции, словари, очередь и стек."""
from collections import deque


def stock_value(products):
    """products: dict[sku] = {name, quantity, price}."""
    return sum(p['quantity'] * p['price'] for p in products.values())


def receive(products, sku, count):
    if sku not in products or count <= 0:
        raise ValueError('Нет товара или неверное количество')
    products[sku]['quantity'] += count


def sell(products, sku, count):
    if sku not in products or count <= 0 or products[sku]['quantity'] < count:
        raise ValueError('Недостаточно товара или неверный артикул')
    products[sku]['quantity'] -= count


def find(products, query):
    return {sku: p for sku, p in products.items() if query.casefold() in (sku + ' ' + p['name']).casefold()}


def priority_tasks(normal, urgent):
    normal, urgent = deque(normal), deque(urgent)
    result = []
    while urgent or normal:
        result.append((urgent if urgent else normal).popleft())
    return result


def undo_stack(actions):
    return actions.pop() if actions else None


if __name__ == '__main__':
    items = {'PH-001': {'name': 'Смартфон', 'quantity': 5, 'price': 120000}}
    receive(items, 'PH-001', 2)
    sell(items, 'PH-001', 1)
    assert stock_value(items) == 720000
    assert len(find(items, 'смарт')) == 1
    assert priority_tasks(['обычная'], ['срочная']) == ['срочная', 'обычная']
    assert undo_stack([]) is None
    print('Демонстрация коллекций успешно выполнена:', items)
