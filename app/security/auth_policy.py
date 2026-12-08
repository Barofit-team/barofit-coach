# Identity Service의 Access Token 발급 규격
JWT_ISSUER = "barofit-identity"
JWT_AUDIENCE = "barofit-api"
JWT_ALGORITHM = "RS256"

ACCESS_TOKEN_TTL = 900
JWT_CLOCK_SKEW = 30
MAX_TOKEN_LENGTH = 8192

JWKS_CACHE_TTL = 300
JWKS_REFRESH_INTERVAL = 10
JWKS_TIMEOUT = 5

REQUIRED_CLAIMS = (
    "iss",
    "aud",
    "sub",
    "iat",
    "exp",
    "jti",
    "role",
)


class AuthenticationError(Exception):
    pass


class AuthenticationUnavailableError(Exception):
    pass
