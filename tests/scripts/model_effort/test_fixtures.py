"""Fixture resolution (model_effort.fixtures)."""

from __future__ import annotations

import pytest
from ab_inputs import make_directory_fixture, make_file_fixture, write_expected
from model_effort import fixtures as fixture_resolution
from model_effort.errors import UsageError


class TestIsExpectedClean:
    def test_expected_status_pass_is_clean(self):
        entry = {"agents": {"a": {"expectedStatus": "pass"}}}

        assert fixture_resolution.is_expected_clean(entry, "a") is True

    def test_expected_status_skip_is_clean(self):
        entry = {"agents": {"a": {"expectedStatus": "skip"}}}

        assert fixture_resolution.is_expected_clean(entry, "a") is True

    def test_expected_status_fail_is_not_clean(self):
        entry = {"agents": {"a": {"expectedStatus": "fail"}}}

        assert fixture_resolution.is_expected_clean(entry, "a") is False

    def test_agent_missing_from_entry_is_not_clean(self):
        assert fixture_resolution.is_expected_clean({"agents": {}}, "a") is False

    @pytest.mark.parametrize("expectation", [{"expectedStatus": "warn"}, {}])
    def test_warn_or_missing_expected_status_is_not_clean(self, expectation):
        entry = {"agents": {"a": expectation}}

        assert fixture_resolution.is_expected_clean(entry, "a") is False

    def test_null_agent_expectation_is_not_clean(self):
        assert (
            fixture_resolution.is_expected_clean({"agents": {"a": None}}, "a") is False
        )


class TestIsExpectedSkip:
    @pytest.mark.parametrize(("status", "skip"), [("skip", True), ("pass", False)])
    def test_only_expected_status_skip_is_a_skip(self, status, skip):
        entry = {"agents": {"a": {"expectedStatus": status}}}

        assert fixture_resolution.is_expected_skip(entry, "a") is skip

    def test_null_agent_expectation_is_not_a_skip(self):
        assert (
            fixture_resolution.is_expected_skip({"agents": {"a": None}}, "a") is False
        )


class TestDescribeFixture:
    def test_file_stem_drops_one_extension_and_kind_is_file(self, fixture_root):
        path = make_file_fixture(fixture_root, "a.b.html")

        assert fixture_resolution.describe_fixture(path) == (
            "a.b",
            fixture_resolution.FixtureKind.FILE,
        )

    def test_directory_stem_is_its_name_and_kind_is_directory(self, fixture_root):
        path = make_directory_fixture(fixture_root)

        assert fixture_resolution.describe_fixture(path) == (
            "service",
            fixture_resolution.FixtureKind.DIRECTORY,
        )


class TestStagedName:
    def test_a_known_stem_has_a_pinned_digest_name(self, fixture_root):
        # Independent anchor: sha256("clean-form")[:10], computed outside the code.
        path = make_file_fixture(fixture_root, "clean-form.html")

        assert fixture_resolution.staged_name(path) == "241234a5e7.html"

    @pytest.mark.parametrize(
        ("name", "suffix"),
        [
            ("x.test.ts", ".test.ts"),
            ("x.spec.js", ".spec.js"),
            ("fp-effect-boundary.adapter.ts", ".adapter.ts"),
            ("rr-form.component.ts", ".component.ts"),
        ],
    )
    def test_every_dotted_suffix_after_the_stem_survives_staging(
        self, fixture_root, name, suffix
    ):
        path = make_file_fixture(fixture_root, name)

        assert fixture_resolution.staged_name(path).endswith(suffix)

    def test_the_name_is_deterministic_and_differs_per_stem(self, fixture_root):
        one = make_file_fixture(fixture_root, "one.md")
        two = make_file_fixture(fixture_root, "two.md")

        assert fixture_resolution.staged_name(one) == fixture_resolution.staged_name(
            one
        )
        assert fixture_resolution.staged_name(one) != fixture_resolution.staged_name(
            two
        )

    def test_a_file_keeps_its_suffixes_and_a_directory_keeps_none(self, fixture_root):
        multi = make_file_fixture(fixture_root, "a.tar.gz")
        bare = make_file_fixture(fixture_root, "noext")
        directory = fixture_root / "svc.v2"
        directory.mkdir()

        assert fixture_resolution.staged_name(multi).endswith(".tar.gz")
        assert "." not in fixture_resolution.staged_name(bare)
        assert "." not in fixture_resolution.staged_name(directory)


class TestResolveFixtures:
    def test_agent_named_by_no_expected_entry_is_refused_saying_so(
        self, expected_dir, fixture_root
    ):
        write_expected(expected_dir, "other-case", "other", "pass")

        with pytest.raises(UsageError) as excinfo:
            fixture_resolution.resolve_fixtures(
                "scout", None, expected_dir, fixture_root
            )

        assert "no evals/expected entry names it" in str(excinfo.value)

    def test_entries_without_a_matching_fixture_are_refused_listing_the_stems(
        self, expected_dir, fixture_root
    ):
        write_expected(expected_dir, "ghost-case", "scout", "pass")
        write_expected(expected_dir, "phantom-case", "scout", "fail")

        with pytest.raises(UsageError) as excinfo:
            fixture_resolution.resolve_fixtures(
                "scout", None, expected_dir, fixture_root
            )

        message = str(excinfo.value)
        assert "entries exist but no fixture matches" in message
        assert "ghost-case" in message and "phantom-case" in message
        assert "no evals/expected entry names it" not in message

    def test_runnable_fixtures_carry_kind_path_and_expected_clean(
        self, expected_dir, fixture_root
    ):
        write_expected(expected_dir, "clean-form", "scout", "pass")
        write_expected(expected_dir, "layered-svc", "scout", "fail")
        form = make_file_fixture(fixture_root, "clean-form.html")
        service = fixture_root / "layered-svc"
        service.mkdir()

        resolved = fixture_resolution.resolve_fixtures(
            "scout", None, expected_dir, fixture_root
        )

        assert resolved == [
            fixture_resolution.ResolvedFixture(
                stem="clean-form",
                path=form,
                kind=fixture_resolution.FixtureKind.FILE,
                expected_clean=True,
            ),
            fixture_resolution.ResolvedFixture(
                stem="layered-svc",
                path=service,
                kind=fixture_resolution.FixtureKind.DIRECTORY,
                expected_clean=False,
            ),
        ]

    def test_a_skip_expected_fixture_resolves_as_clean_and_skip(
        self, expected_dir, fixture_root
    ):
        write_expected(expected_dir, "out-of-scope", "scout", "skip")
        make_file_fixture(fixture_root, "out-of-scope.md")

        (resolved,) = fixture_resolution.resolve_fixtures(
            "scout", None, expected_dir, fixture_root
        )

        assert (resolved.expected_clean, resolved.expected_skip) == (True, True)

    def test_missing_fixtures_directory_is_refused_naming_it(
        self, expected_dir, tmp_path
    ):
        write_expected(expected_dir, "clean-form", "scout", "pass")
        missing = tmp_path / "no-fixtures"

        with pytest.raises(UsageError) as excinfo:
            fixture_resolution.resolve_fixtures("scout", None, expected_dir, missing)

        assert str(missing) in str(excinfo.value)

    def test_malformed_expected_json_is_refused_naming_the_file(
        self, expected_dir, fixture_root
    ):
        (expected_dir / "broken.json").write_text("{not json", encoding="utf-8")

        with pytest.raises(UsageError) as excinfo:
            fixture_resolution.resolve_fixtures(
                "scout", None, expected_dir, fixture_root
            )

        assert str(expected_dir / "broken.json") in str(excinfo.value)
