"""Fixture module for the test-shape audit: tests whose asserts are trivial
(`callable`, `isinstance`, `is not None`) and near-misses that are not."""

from unittest import mock

import pytest


def test_function_is_callable(fn):
    assert callable(fn)


def test_value_is_not_none(x):
    assert x is not None


def test_value_is_instance_of_one_of_two_types(x):
    assert isinstance(x, (list, tuple))


def test_every_assert_is_trivial(fn, x):
    assert callable(fn)
    assert x is not None
    assert isinstance(x, int)


def test_instance_check_then_equality(x):
    assert isinstance(x, list)
    assert x == [1, 2]


def test_callable_inside_a_raises_block(fn):
    with pytest.raises(ValueError):
        assert callable(fn)


def test_not_none_with_a_mock_assert_call(x):
    callback = mock.Mock()
    callback(x)
    callback.assert_called_once()
    assert x is not None


def test_not_none_with_an_assert_helper_call(x):
    assert_valid(x)
    assert x is not None


def assert_valid(value):
    return value


def test_without_any_assert(x):
    x.run()


def test_value_is_none(x):
    assert x is None


def test_callable_with_two_arguments(fn, x):
    assert callable(fn, x)


def test_function_is_not_callable(fn):
    assert not callable(fn)


def test_assert_only_inside_a_nested_def(fn):
    def check():
        assert callable(fn)

    check()
