"""Session-cookie auth. Users are Django users with username == normalized email."""
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

User = get_user_model()


def _user_json(user):
    return {"id": user.id, "email": user.username}


def _credentials(request):
    email = str(request.data.get("email", "")).strip().lower()
    password = str(request.data.get("password", ""))
    return email, password


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf(request):
    """Sets the csrftoken cookie so the SPA can send X-CSRFToken."""
    return Response({"ok": True})


@api_view(["POST"])
@permission_classes([AllowAny])
def signup(request):
    email, password = _credentials(request)
    try:
        validate_email(email)
    except ValidationError:
        return Response({"error": "Enter a valid email address."}, status=400)
    try:
        validate_password(password)
    except ValidationError as e:
        return Response({"error": " ".join(e.messages)}, status=400)
    try:
        user = User.objects.create_user(username=email, email=email, password=password)
    except IntegrityError:
        return Response({"error": "An account with this email already exists."}, status=409)
    login(request, user)
    return Response(_user_json(user), status=201)


@api_view(["POST"])
@permission_classes([AllowAny])
def login_view(request):
    email, password = _credentials(request)
    user = authenticate(request, username=email, password=password)
    if user is None:
        return Response({"error": "Invalid email or password."}, status=400)
    login(request, user)  # rotates the session key (prevents fixation)
    return Response(_user_json(user))


@api_view(["POST"])
@permission_classes([AllowAny])
def logout_view(request):
    logout(request)
    return Response({"ok": True})


@api_view(["GET"])
def me(request):
    return Response(_user_json(request.user))
