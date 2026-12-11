"""The LiveKit URL returned to browsers follows the host they used when .env still says localhost."""

import pytest

from app.api.livekit import public_livekit_url


@pytest.mark.parametrize(
    ("configured", "host", "expected"),
    [
        ("ws://localhost:7880", "203.0.113.7:3000", "ws://203.0.113.7:7880"),      # droplet IP
        ("ws://localhost:7880", "demo.example.com", "ws://demo.example.com:7880"),  # domain, no port
        ("ws://127.0.0.1:7880", "192.168.1.70:3000", "ws://192.168.1.70:7880"),    # LAN
        ("ws://localhost:7880", "[2001:db8::1]:3000", "ws://[2001:db8::1]:7880"),  # IPv6
        ("ws://localhost:7880", "a.example.com, proxy.internal", "ws://a.example.com:7880"),
        ("ws://localhost:7880", "localhost:3000", "ws://localhost:7880"),           # local browser
        ("ws://localhost:7880", "127.0.0.1:3000", "ws://localhost:7880"),
        ("ws://localhost:7880", None, "ws://localhost:7880"),
        ("wss://lk.example.com", "203.0.113.7:3000", "wss://lk.example.com"),       # explicit: untouched
        ("wss://x.livekit.cloud", "demo.example.com", "wss://x.livekit.cloud"),
    ],
)
def test_public_livekit_url(configured, host, expected):
    assert public_livekit_url(configured, host) == expected
