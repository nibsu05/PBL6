"""Verify Cloudflare Access at the origin before allowing access to the private map."""

import re


class CloudflareAccess:
    def __init__(self, hostname, team, audience):
        import jwt

        hostname = hostname.lower()
        hostname_part = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if not re.fullmatch(rf"(?:{hostname_part}\.)+[a-z]{{2,63}}", hostname):
            raise ValueError("Use a public DNS hostname without scheme or port")
        if not re.fullmatch(hostname_part, team):
            raise ValueError("Use the Cloudflare Access team slug")
        if not re.fullmatch(r"[a-f0-9]{64}", audience):
            raise ValueError("Use the 64-character Cloudflare Access application audience")
        self.hostname = hostname
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.audience = audience
        self.jwt = jwt
        self.keys = jwt.PyJWKClient(f"{self.issuer}/cdn-cgi/access/certs", lifespan=300, timeout=5)

    def authorize(self, token):
        if not token or len(token) > 12000:
            return False
        try:
            header = self.jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not header.get("kid"):
                return False
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = self.jwt.decode(token, key, algorithms=["RS256"], audience=self.audience, issuer=self.issuer,
                                     options={"require": ["exp", "iat", "iss", "aud", "sub"]})
            return bool(claims.get("email") and claims.get("type") == "app")
        except (self.jwt.PyJWTError, ValueError, OSError):
            return False
