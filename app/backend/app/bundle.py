"""다른 PC 로 옮길 발표용 파일 묶음(zip)을 만든다.

실행: uv run python -m app.bundle   (결과: data/bundle/, 커밋하지 않는다)

묶음 안의 배치 (앱 기본 설정 MACRO_ETF_DIR=../Macro-ETF 와 맞는다)
  README.txt, 1_setup.bat, 2_check.bat, 3_start.bat
  macro-etf-app/  커밋된 파일 + 화면(dist) + 뉴스 설정 + DB 사본
  Macro-ETF/      제안 기록(proposals.csv)과 날짜별 분석 원본만
.env 는 넣지 않는다. 뉴스 내용이 들어 있으므로 본인 PC 로만 옮긴다.
"""

import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath

from app.core.config import ROOT, get_settings

TOP = "macro-etf-presentation"
LAUNCHERS = ("README.txt", "1_setup.bat", "2_check.bat", "3_start.bat")
SECRET_SUFFIXES = ("_KEY", "_SECRET", "_TOKEN", "_HASH", "_ACCOUNT_NO")
MIN_SECRET_LENGTH = 8


class BundleError(RuntimeError):
    """묶음을 만들면 안 되는 상태다."""


@dataclass(frozen=True)
class BundleFile:
    """묶음 안의 경로와 실제 파일."""

    target: str
    source: Path


class GitTree:
    """git 이 관리하는 파일 목록과 변경 여부를 알려준다."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def changes(self) -> str:
        return self._git("status", "--porcelain").decode("utf-8", "replace").strip()

    def files(self) -> list[str]:
        return [f for f in self._git("ls-files", "-z").decode("utf-8").split("\0") if f]

    def _git(self, *args: str) -> bytes:
        done = subprocess.run(
            ["git", *args], cwd=self.root, capture_output=True, timeout=30, check=True
        )
        return done.stdout


class SecretScanner:
    """비밀 파일 이름과 .env 의 실제 키 값을 찾는다. 값은 출력하지 않는다."""

    BLOCKED_NAMES = (".env",)
    BLOCKED_SUFFIXES = (".session", ".pem", ".key")
    BLOCKED_FOLDERS = ("secrets",)

    def __init__(self, env_file: Path) -> None:
        self._values = self._read(env_file)

    def check(self, files: Iterable[BundleFile]) -> None:
        for file in files:
            path = PurePosixPath(file.target)
            if (
                path.name in self.BLOCKED_NAMES
                or path.suffix in self.BLOCKED_SUFFIXES
                or any(part in self.BLOCKED_FOLDERS for part in path.parts)
            ):
                raise BundleError(f"비밀 파일은 넣을 수 없습니다: {file.target}")
            content = file.source.read_bytes()
            for name, value in self._values.items():
                if value in content:
                    raise BundleError(f"{name} 값이 들어 있는 파일이 있습니다: {file.target}")

    @staticmethod
    def _read(env_file: Path) -> dict[str, bytes]:
        if not env_file.exists():
            return {}
        found = {}
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.partition("=")
            name, value = name.strip(), value.strip().strip("\"'")
            if separator and name.endswith(SECRET_SUFFIXES) and len(value) >= MIN_SECRET_LENGTH:
                found[name] = value.encode()
        return found


class BundlePlanner:
    """묶음에 넣을 파일을 고른다. 필요한 파일이 없으면 멈춘다."""

    def __init__(self, root: Path, records: Path, tree: GitTree) -> None:
        self.root, self.records, self.tree = root, records, tree

    def plan(self, database: Path) -> list[BundleFile]:
        """database 는 원본이 아니라 미리 만든 DB 사본이다."""
        if self.tree.changes():
            raise BundleError("커밋하지 않은 변경이 있습니다. 먼저 커밋하세요.")
        launchers = self.root / "scripts" / "presentation"
        files = [BundleFile(name, launchers / name) for name in LAUNCHERS]
        files += [BundleFile(f"macro-etf-app/{f}", self.root / f) for f in self.tree.files()]

        dist = self._folder(self.root / "frontend" / "dist", "**/*")
        self._check_fresh(dist)
        files += [self._app_file(path) for path in dist]
        news = self.root / "config" / "news.yaml"
        if news.exists():  # 없으면 앱의 기본 뉴스 설정을 쓴다
            files.append(self._app_file(news))
        files.append(BundleFile("macro-etf-app/data/app.db", database))

        log = self.records / "reports" / "live" / "proposals.csv"
        analysis = self._folder(self.records / "data" / "news" / "analysis", "*.json")
        for path in (log, *analysis):
            target = path.relative_to(self.records).as_posix()
            files.append(BundleFile(f"Macro-ETF/{target}", path))
        missing = [f.target for f in files if not f.source.is_file()]
        if missing:
            raise BundleError(f"필요한 파일이 없습니다: {', '.join(missing[:5])}")
        return files

    def _check_fresh(self, dist: list[Path]) -> None:
        """화면 코드를 고친 뒤 빌드하지 않았으면 멈춘다. 예전 화면으로 발표하지 않기 위해서다."""
        built = max(p.stat().st_mtime for p in dist)
        sources = (self.root / "frontend" / "src").rglob("*")
        if any(p.is_file() and p.stat().st_mtime > built for p in sources):
            raise BundleError("화면이 최신이 아닙니다. frontend 에서 npm run build 를 실행하세요.")

    def _app_file(self, path: Path) -> BundleFile:
        return BundleFile(f"macro-etf-app/{path.relative_to(self.root).as_posix()}", path)

    @staticmethod
    def _folder(folder: Path, pattern: str) -> list[Path]:
        found = sorted(p for p in folder.glob(pattern) if p.is_file())
        if not found:
            raise BundleError(f"필요한 폴더가 비어 있거나 없습니다: {folder}")
        return found


class DatabaseCopier:
    """앱이 켜져 있어도 안전하게 SQLite 사본을 만든다. 원본은 읽기 전용으로 연다."""

    def copy(self, source: Path, target: Path) -> None:
        if not source.exists():
            raise BundleError("data/app.db 가 없습니다. 앱을 한 번 실행하세요.")
        uri = f"{source.resolve().as_uri()}?mode=ro"
        with (
            closing(sqlite3.connect(uri, uri=True)) as src,
            closing(sqlite3.connect(target)) as dst,
        ):
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BundleError("DB 사본이 올바르지 않습니다.")


class BundleBuilder:
    """파일을 고르고, 비밀값을 검사한 뒤 zip 을 만든다."""

    def __init__(
        self, planner: BundlePlanner, scanner: SecretScanner, copier: DatabaseCopier
    ) -> None:
        self.planner, self.scanner, self.copier = planner, scanner, copier

    def build(self, database: Path, output: Path) -> list[BundleFile]:
        with tempfile.TemporaryDirectory() as folder:
            copied = Path(folder) / "app.db"
            self.copier.copy(database, copied)
            files = self.planner.plan(copied)
            self.scanner.check(files)
            output.parent.mkdir(parents=True, exist_ok=True)
            partial = output.with_suffix(".partial")
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
                for file in files:
                    archive.write(file.source, f"{TOP}/{file.target}")
            partial.replace(output)  # 만들다 멈춘 파일이 완성본처럼 보이지 않게
        return files


def main() -> int:
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    records = (ROOT / get_settings().macro_etf_dir).resolve()
    output = ROOT / "data" / "bundle" / f"{TOP}_{date.today().isoformat()}.zip"
    builder = BundleBuilder(
        BundlePlanner(ROOT, records, GitTree(ROOT)),
        SecretScanner(ROOT / ".env"),
        DatabaseCopier(),
    )
    try:
        files = builder.build(ROOT / "data" / "app.db", output)
    except (BundleError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"묶음을 만들지 못했습니다: {exc}")
        return 1
    days = sorted(PurePosixPath(f.target).stem for f in files if "/news/analysis/" in f.target)
    print(f"파일 {len(files)}개, {output.stat().st_size / 1_000_000:.1f}MB")
    print(f"분석 원본: {', '.join(days)}")
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
