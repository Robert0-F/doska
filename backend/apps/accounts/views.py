from django.contrib.auth import authenticate
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.boards.models import BoardMember

from .models import User


def serialize_me(user: User) -> dict:
    membership = user.memberships.select_related("organization").first()
    board_memberships = (
        BoardMember.objects.filter(user=user)
        .select_related("board")
        .order_by("board_id")
    )
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.name,
        "role": membership.role if membership else None,
        "organization": membership.organization.name if membership else None,
        "boards": [
            {"id": item.board_id, "title": item.board.title, "role": item.role}
            for item in board_memberships
        ],
    }


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response({"detail": "Неверный логин или пароль"}, status=401)
        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": serialize_me(user),
            }
        )


class MeView(APIView):
    def get(self, request):
        return Response(serialize_me(request.user))
