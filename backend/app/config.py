from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Database
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = ""
    MYSQL_DB: str = "digital_colleague"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # JWT
    JWT_SECRET_KEY: str
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    JWT_ALGORITHM: str = "HS256"

    # CoPaw
    COPAW_BASE_URL: str = "http://copaw:8088"
    COPAW_SERVICE_SECRET: str = ""

    # Storage
    STORAGE_ROOT: str = "/data/digital-colleague/storage"

    # AES Encryption
    AES_ENCRYPTION_KEY: str

    # Organization
    DEFAULT_ORG_ID: int = 1

    # ── IDTrust OAuth2（浏览器走本系统的 GET /api/v1/auth/login_idt）────────
    # 客户端凭证，须在 IDTrust 控制台登记与下方 PUBLIC 一致的 redirect_uri
    IDT_CLIENT_ID: str = "2173430380"
    IDT_CLIENT_SECRET: str = "1a1ebb6b433b29323fddd6597e84597b"
    IDT_AUTH_URL: str = "https://idtrust.atrust.sangfor.com/oauth2/authorize"
    IDT_TOKEN_URL: str = "https://idtrust.atrust.sangfor.com/oauth2/token"
    IDT_USER_INFO_URL: str = "https://idtrust.atrust.sangfor.com/oauth2/get_user_info"
    # 第一步未带 state 时：OAuth redirect_uri = {本字段}/api/v1/auth/login_idt（须与控制台完全一致）
    IDT_PUBLIC_API_BASE: str = "https://agent-sundray.atrust.sangfor.com"
    PLATFORM_PUBLIC_BASE: str = ""
    # CoPaw（企微网关）调 im-auth/clear-im-auth 的基地址，须为 CoPaw 进程直连可达的 FastAPI，
    # 不要用浏览器走的 aTrust 公网域名（易被 307 拦截）。Docker 可改为 http://backend:8001/...
    PLATFORM_INTERNAL_WECOM_BASE: str = (
        "http://127.0.0.1:8001/api/v1/internal/wecom"
    )

    @property
    def database_url(self) -> str:
        return f"mysql+asyncmy://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}"

    @property
    def internal_wecom_api_base(self) -> str:
        internal = (self.PLATFORM_INTERNAL_WECOM_BASE or "").strip().rstrip("/")
        if internal:
            return internal
        root = (
            (self.PLATFORM_PUBLIC_BASE or self.IDT_PUBLIC_API_BASE or "").strip().rstrip(
                "/"
            )
        )
        if not root:
            return ""
        return f"{root}/api/v1/internal/wecom"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
