from urllib.parse import urlsplit

def validate_destination_url(url: str, approved_origins: list[str]) -> str:
    try:
        parsed = urlsplit(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        valid = (
            parsed.scheme == "http"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and parsed.port is not None
            and not parsed.query
            and not parsed.fragment
            and origin in approved_origins
        )
    except ValueError:
        valid = False

    if not valid:
        raise ValueError("Destination must use an explicitly approved local origin")
    return url
