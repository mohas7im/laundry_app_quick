from django.conf import settings

from .tokens import remember_of


def _base_kwargs():
    cfg = settings.AUTH_COOKIE
    return {
        'secure': cfg['SECURE'],
        'httponly': True,
        'samesite': cfg['SAMESITE'],
        'domain': cfg['DOMAIN'],
    }


def set_auth_cookies(response, access, refresh=None):
    """
    "Stay signed in" ticked: the cookies carry a max-age (the refresh one 30 days).
    Not ticked: no max-age, so the browser drops both when it closes (a session cookie);
    the short refresh lifetime is in the token itself (accounts/tokens.py).
    """
    cfg = settings.AUTH_COOKIE
    jwt = settings.SIMPLE_JWT
    remember = remember_of(refresh if refresh is not None else access)

    response.set_cookie(
        cfg['ACCESS_NAME'],
        str(access),
        max_age=int(jwt['ACCESS_TOKEN_LIFETIME'].total_seconds()) if remember else None,
        path=cfg['ACCESS_PATH'],
        **_base_kwargs(),
    )
    if refresh is not None:
        response.set_cookie(
            cfg['REFRESH_NAME'],
            str(refresh),
            max_age=int(jwt['REFRESH_TOKEN_LIFETIME'].total_seconds()) if remember else None,
            path=cfg['REFRESH_PATH'],
            **_base_kwargs(),
        )
    return response


def clear_auth_cookies(response):
    cfg = settings.AUTH_COOKIE
    response.delete_cookie(cfg['ACCESS_NAME'], path=cfg['ACCESS_PATH'], domain=cfg['DOMAIN'], samesite=cfg['SAMESITE'])
    response.delete_cookie(cfg['REFRESH_NAME'], path=cfg['REFRESH_PATH'], domain=cfg['DOMAIN'], samesite=cfg['SAMESITE'])
    return response
