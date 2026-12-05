from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from app.core.dependencies import get_current_user
from app.modules.auth.schemas import AuthResponse, LoginRequest, SignupRequest
from app.modules.auth.service import login, signup

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup_endpoint(body: SignupRequest):
    return signup(body.email, body.password, body.full_name, body.phone)


@router.post("/login", response_model=AuthResponse)
def login_endpoint(body: LoginRequest, background_tasks: BackgroundTasks):
    return login(body.email, body.password, background_tasks)


@router.get("/me")
def get_me(user: dict = Depends(get_current_user)):
    return user
