from app.config import load_settings
from app.net.bonjour import SERVICE_TYPE, service_info


def test_the_service_advertises_the_api_version() -> None:
    info = service_info(load_settings())
    assert info.type == SERVICE_TYPE
    assert info.properties[b"api_version"] == b"1.0.0"
    assert info.port == 8000
