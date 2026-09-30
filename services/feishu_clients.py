import lark_oapi as lark
from config import APP_ID_B, APP_SECRET_B, validate_b_config

validate_b_config()

api_client_b = (
    lark.Client.builder()
    .app_id(APP_ID_B)
    .app_secret(APP_SECRET_B)
    .log_level(lark.LogLevel.INFO)
    .build()
)
