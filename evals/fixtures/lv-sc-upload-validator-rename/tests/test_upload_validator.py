import pytest
from src.upload_validator import (
    FILES_PER_REQUEST,
    MAX_NAME_LENGTH,
    MAX_UPLOAD_BYTES,
    describe_size,
    upload,
)


def test_an_allowed_file_within_the_limit_returns_201_and_its_stored_name():
    assert upload([("photo.png", 1000)]) == (201, {"stored": ["photo.png"]})


def test_a_file_of_exactly_the_size_limit_is_accepted():
    status, _ = upload([("scan.pdf", MAX_UPLOAD_BYTES)])
    assert status == 201


def test_a_file_one_byte_over_the_size_limit_is_refused_with_413():
    assert upload([("scan.pdf", MAX_UPLOAD_BYTES + 1)]) == (
        413,
        {"error": "file too large"},
    )


@pytest.mark.parametrize("filename", ["notes.txt", "run.exe", "archive.zip"])
def test_a_file_type_outside_the_allowed_list_is_refused_with_415(filename):
    assert upload([(filename, 10)]) == (415, {"error": "type not allowed"})


def test_a_request_with_the_maximum_number_of_files_is_accepted():
    status, _ = upload([("a.png", 1)] * FILES_PER_REQUEST)
    assert status == 201


def test_a_request_with_one_file_too_many_is_refused_with_400():
    assert upload([("a.png", 1)] * (FILES_PER_REQUEST + 1)) == (
        400,
        {"error": "too many files"},
    )


def test_a_stored_name_is_lower_case_with_hyphens_for_spaces():
    _, body = upload([("Holiday Photo.PNG", 10)])
    assert body["stored"] == ["holiday-photo.png"]


def test_a_long_name_is_cut_to_the_maximum_length_and_keeps_its_extension():
    _, body = upload([("a" * 150 + ".png", 10)])
    assert (len(body["stored"][0]), body["stored"][0].endswith(".png")) == (
        MAX_NAME_LENGTH,
        True,
    )


@pytest.mark.parametrize(
    ("size_bytes", "text"),
    [(0, "0 KB"), (1, "1 KB"), (1024, "1 KB"), (1025, "2 KB")],
)
def test_describe_size_rounds_up_to_whole_kilobytes(size_bytes, text):
    assert describe_size(size_bytes) == text
