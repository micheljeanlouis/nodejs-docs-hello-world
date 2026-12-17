from contextlib import contextmanager


class InvalidInput(ValueError):
    def __init__(self, message, field=None, section=None, index=None):
        super().__init__(message)
        self.field = field
        self.section = section
        self.index = index


@contextmanager
def row_context(section, index):
    try:
        yield
    except InvalidInput as error:
        error.section = section
        error.index = index
        raise


def require_unique(values, label, section, field):
    seen = set()
    for index, value in enumerate(values):
        if value in seen:
            raise InvalidInput(f"{label} must be unique.", field, section, index)
        seen.add(value)
