"""모듈 서비스의 공통 부모. 각 모듈의 service.py 는 이 클래스를 상속한 서비스 클래스를 둔다."""

from typing import Any, ClassVar

from app.core.config import module_status


class ModuleService:
    """모듈 하나의 비즈니스 로직 창구.

    router.py 는 이 클래스의 인스턴스만 부른다. 외부 API 호출, DB 접근, 계산은
    역할별 클래스로 따로 만들고 생성자에서 받아 조립한다 (CLAUDE.md 의 코딩 규칙).
    """

    name: ClassVar[str]
    # 기능 이름 -> 필요한 설정 필드. 키가 없으면 그 기능만 꺼진다.
    features: ClassVar[dict[str, list[str]]]

    def status(self) -> dict[str, Any]:
        return module_status(self.name, self.features)
