import re

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$")


def is_valid_username(name):
    if not 3 <= len(name) <= 20:
        return False
    return name.isalnum()


def is_valid_email(email):
    return bool(_EMAIL.match(email.lower()))


def is_valid_age(age):
    if not isinstance(age, int):
        return False
    return age >= 0  # planted bug: missing upper bound (age <= 150)


def validate_user(user):
    errors = []
    if not is_valid_username(user.get("name", "")):
        errors.append("name")
    if not is_valid_email(user.get("email", "")):
        errors.append("email")
    if not is_valid_age(user.get("age")):
        errors.append("age")
    return errors
