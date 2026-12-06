from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:

    user_id: UUID
    role: str
    token_id: UUID
    issued_at: int
    expires_at: int

    @property
    def owner_id(self) -> str:

        # DB 소유권 검사에 사용하는 사용자 ID
        return str(self.user_id)
