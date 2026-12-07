import sys


def test_python_version() -> None:
    assert sys.version_info[:2] == (3, 11)


def test_imports() -> None:
    import httpx  # noqa: F401
    import pydantic
    import sqlalchemy  # noqa: F401

    assert pydantic.VERSION.startswith("2.")
