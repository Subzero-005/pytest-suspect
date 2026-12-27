from accounts.validators import is_valid_age, is_valid_email, is_valid_username, validate_user


def test_username_ok():
    assert is_valid_username("alice42")


def test_username_too_short():
    assert not is_valid_username("al")


def test_username_symbols():
    assert not is_valid_username("al ice!")


def test_email_ok():
    assert is_valid_email("a@example.com")


def test_email_bad():
    assert not is_valid_email("not-an-email")


def test_age_ok():
    assert is_valid_age(30)


def test_age_negative():
    assert not is_valid_age(-1)


def test_age_not_int():
    assert not is_valid_age("30")


def test_age_too_old():
    assert not is_valid_age(200)


def test_validate_user_ok():
    assert validate_user({"name": "bob", "email": "bob@x.org", "age": 40}) == []


def test_validate_user_bad_email():
    assert validate_user({"name": "bob", "email": "nope", "age": 40}) == ["email"]


def test_validate_user_too_old():
    assert validate_user({"name": "bob", "email": "bob@x.org", "age": 999}) == ["age"]
