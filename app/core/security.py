from datetime import datetime, timedelta, timezone

from typing import Optional

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.users import User
from app.rag.access_policy import normalize_role

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)

SECRET_KEY = settings.secret_key

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
     return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict) -> str:
     to_encode = data.copy()
     expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
     to_encode.update({"exp": expire})
     
     encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=settings.algorithm)
     
     return encoded_jwt

def verify_access_token(token: str) -> Optional[dict]:
     try:
          payload = jwt.decode(token, SECRET_KEY, algorithms=[settings.algorithm])
          
          username = payload.get("sub")
          role = payload.get("role")
          
          if username is None or role is None:
               raise JWTError("Invalid token: missing username or role")
          
          return {"username": username, "role": role}
     except JWTError:
          return None
     
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def get_current_user(
     token: str = Depends(oauth2_scheme),
     db: Session = Depends(get_db),
) -> Optional[dict]:
     payload = verify_access_token(token)

     if payload is None:
          raise HTTPException(
               status_code=401,
               detail="Invalid or Expired token",
          )

     user = db.query(User).filter(User.username == payload["username"]).first()
     if user is None:
          raise HTTPException(
               status_code=401,
               detail="Invalid or Expired token",
          )

     try:
          role = normalize_role(user.role)
     except ValueError as exc:
          raise HTTPException(
               status_code=401,
               detail="Invalid or Expired token",
          ) from exc

     return {"username": user.username, "role": role}
