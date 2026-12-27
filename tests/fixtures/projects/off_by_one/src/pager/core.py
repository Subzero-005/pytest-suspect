def page_count(total, size):
    if size <= 0:
        raise ValueError("size must be positive")
    return (total + size - 1) // size


def page_slice(items, page, size):
    start = (page - 1) * size
    end = start + size - 1  # planted bug: off by one, should be start + size
    return items[start:end]


def clamp_page(page, total, size):
    pages = max(page_count(total, size), 1)
    return max(1, min(page, pages))


class Paginator:
    def __init__(self, items, size):
        self.items = list(items)
        self.size = size

    def pages(self):
        return page_count(len(self.items), self.size)

    def page(self, number):
        number = clamp_page(number, len(self.items), self.size)
        return page_slice(self.items, number, self.size)
