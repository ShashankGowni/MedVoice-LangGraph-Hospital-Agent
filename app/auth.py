"""Signed JWT access tokens, with server-side session and revocation checks."""
import os, secrets, time
from pathlib import Path
import jwt
from .db import AccessDenied

class Auth:
    def __init__(self,db,secret=None):
        self.db=db
        secret=secret or os.getenv("JWT_SECRET","")
        if not secret:
            path=db.path.parent/"jwt.key"
            try:
                fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                with os.fdopen(fd,"w") as f:f.write(secrets.token_urlsafe(48))
            except FileExistsError: pass
            secret=path.read_text().strip()
        if len(secret)<32:raise ValueError("JWT_SECRET must have at least 32 characters.")
        self.secret=secret
    def issue(self,user_id):
        now=int(time.time());jti=secrets.token_urlsafe(24);expires=now+1800
        token=jwt.encode({"sub":user_id,"jti":jti,"iat":now,"exp":expires,"iss":"medvoice","aud":"medvoice-api"},self.secret,algorithm="HS256")
        self.db.create_session(user_id,jti,expires)
        return token
    def verify(self,token):
        try:
            claims=jwt.decode(token,self.secret,algorithms=["HS256"],issuer="medvoice",audience="medvoice-api",options={"require":["sub","jti","iat","exp","iss","aud"]})
        except jwt.InvalidTokenError:raise AccessDenied("Invalid or expired token.")
        return self.db.require_session(claims["jti"],claims["sub"])
