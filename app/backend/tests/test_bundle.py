"""발표용 묶음: 넣을 파일, 비밀값 차단, DB 사본. 임시 폴더만 쓴다."""

import os
import sqlite3
import zipfile
from contextlib import closing

import pytest

from app.bundle import (
    LAUNCHERS,
    TOP,
    BundleBuilder,
    BundleError,
    BundleFile,
    BundlePlanner,
    DatabaseCopier,
    SecretScanner,
)

SECRET = "real-secret-value-123"


class FakeTree:
    def __init__(self, files: list[str], changes: str = "") -> None:
        self._files, self._changes = files, changes

    def files(self) -> list[str]:
        return self._files

    def changes(self) -> str:
        return self._changes


def put(path, text="내용"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "앱 폴더"
    put(root / ".env", f"FRED_API_KEY={SECRET}\nAPP_PORT=8010\nDART_API_KEY=\n")
    put(root / "README.md")
    put(root / "frontend/dist/index.html")
    put(root / "frontend/dist/assets/a.js")
    put(root / "config/news.yaml")
    put(root / "data/verification/AI_검증표.xlsx")
    for name in LAUNCHERS:
        put(root / "scripts/presentation" / name)
    with closing(sqlite3.connect(root / "data/app.db")) as db:
        db.execute("create table t (v)")
        db.execute("insert into t values (7)")
        db.commit()
    return root


@pytest.fixture
def records(tmp_path):
    records = tmp_path / "Macro-ETF"
    put(records / "reports/live/proposals.csv")
    put(records / "data/news/analysis/2026-12-01.json")
    put(records / "data/news/raw/2026-12-01.json")
    put(records / "reports/live/index.html")
    return records


def builder(root, records, tree=None) -> BundleBuilder:
    return BundleBuilder(
        BundlePlanner(root, records, tree or FakeTree(["README.md"])),
        SecretScanner(root / ".env"),
        DatabaseCopier(),
    )


def test_bundle_has_only_the_needed_files_in_the_expected_layout(root, records, tmp_path):
    output = tmp_path / "out/bundle.zip"
    builder(root, records).build(root / "data/app.db", output)
    with zipfile.ZipFile(output) as archive:
        names = set(archive.namelist())
        archive.extractall(tmp_path / "풀린 폴더")
    assert names == {
        *(f"{TOP}/{name}" for name in LAUNCHERS),
        f"{TOP}/macro-etf-app/README.md",
        f"{TOP}/macro-etf-app/frontend/dist/index.html",
        f"{TOP}/macro-etf-app/frontend/dist/assets/a.js",
        f"{TOP}/macro-etf-app/config/news.yaml",
        f"{TOP}/macro-etf-app/data/app.db",
        f"{TOP}/Macro-ETF/reports/live/proposals.csv",
        f"{TOP}/Macro-ETF/data/news/analysis/2026-12-01.json",
    }
    copied = tmp_path / "풀린 폴더" / TOP / "macro-etf-app/data/app.db"
    with closing(sqlite3.connect(copied)) as db:
        assert db.execute("select v from t").fetchall() == [(7,)]
    assert list(output.parent.iterdir()) == [output]


def test_uncommitted_changes_stop_the_bundle(root, records, tmp_path):
    output = tmp_path / "bundle.zip"
    with pytest.raises(BundleError, match="커밋"):
        tree = FakeTree(["README.md"], changes=" M README.md")
        builder(root, records, tree).build(root / "data/app.db", output)
    assert not output.exists()


def test_key_value_in_any_file_stops_the_bundle_without_printing_it(root, records, tmp_path):
    put(root / "README.md", f"키: {SECRET}")
    output = tmp_path / "bundle.zip"
    with pytest.raises(BundleError, match="FRED_API_KEY") as error:
        builder(root, records).build(root / "data/app.db", output)
    assert SECRET not in str(error.value)
    assert not output.exists()


@pytest.mark.parametrize("name", ["a/.env", "a/user.session", "a/secrets/x.txt", "a/b.pem"])
def test_secret_file_names_are_blocked(tmp_path, name):
    file = put(tmp_path / "file")
    with pytest.raises(BundleError, match="비밀 파일"):
        SecretScanner(tmp_path / "none").check([BundleFile(name, file)])


def test_env_example_is_allowed(tmp_path):
    file = put(tmp_path / "file")
    SecretScanner(tmp_path / "none").check([BundleFile("macro-etf-app/.env.example", file)])


@pytest.mark.parametrize(
    "missing",
    ["frontend/dist/index.html", "scripts/presentation/1_setup.bat", "data/app.db"],
)
def test_missing_app_files_stop_the_bundle(root, records, tmp_path, missing):
    (root / missing).unlink()
    (root / "frontend/dist/assets/a.js").unlink()
    with pytest.raises(BundleError):
        builder(root, records).build(root / "data/app.db", tmp_path / "bundle.zip")


def test_screen_built_before_the_last_edit_stops_the_bundle(root, records, tmp_path):
    source = put(root / "frontend/src/App.tsx")
    later = (root / "frontend/dist/index.html").stat().st_mtime + 60
    os.utime(source, (later, later))
    with pytest.raises(BundleError, match="npm run build"):
        builder(root, records).build(root / "data/app.db", tmp_path / "bundle.zip")


def test_missing_records_stop_the_bundle(root, records, tmp_path):
    (records / "reports/live/proposals.csv").unlink()
    with pytest.raises(BundleError, match="proposals.csv"):
        builder(root, records).build(root / "data/app.db", tmp_path / "bundle.zip")
