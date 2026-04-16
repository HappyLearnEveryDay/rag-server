import lark_oapi as lark
from config import APP_ID, APP_SECRET


def build_client() -> lark.Client:
    """构建 lark-oapi 客户端，SDK 自动管理 tenant_access_token 的获取与刷新。"""
    return (
        lark.Client.builder()
        .app_id(APP_ID)
        .app_secret(APP_SECRET)
        .log_level(lark.LogLevel.WARNING)
        .build()
    )
