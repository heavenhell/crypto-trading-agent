from exchange import DEMO_FAPI_BASE, DEMO_SPOT_BASE, demo_api_urls


def test_demo_endpoint_map_is_complete_and_consistent():
    urls = demo_api_urls()

    assert urls["public"] == f"{DEMO_SPOT_BASE}/api/v3"
    assert urls["private"] == f"{DEMO_SPOT_BASE}/api/v3"
    assert urls["v1"] == f"{DEMO_SPOT_BASE}/api/v1"

    futures_keys = {
        "fapiPublic",
        "fapiPublicV2",
        "fapiPublicV3",
        "fapiPrivate",
        "fapiPrivateV2",
        "fapiPrivateV3",
    }
    assert futures_keys <= urls.keys()
    assert all(urls[key].startswith(DEMO_FAPI_BASE) for key in futures_keys)


def test_demo_endpoint_map_returns_a_fresh_copy():
    first = demo_api_urls()
    first["public"] = "changed"

    assert demo_api_urls()["public"] == f"{DEMO_SPOT_BASE}/api/v3"
