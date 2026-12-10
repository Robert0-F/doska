from django.contrib.auth import authenticate
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.boards.audit import record_audit
from apps.boards.models import BoardMember

from .models import Membership, Organization, User


def serialize_me(user: User) -> dict:
    membership = user.memberships.select_related("organization", "user__position").first()
    board_memberships = (
        BoardMember.objects.filter(user=user)
        .select_related("board")
        .order_by("board_id")
    )
    return {
        "id": user.id,
        "username": user.username,
        "account": membership.account if membership else user.username,
        "display_name": user.name,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "position": user.position.name if user.position_id else "",
        "is_admin": bool(membership and membership.is_admin),
        "organization": membership.organization.name if membership else None,
        "organization_id": membership.organization_id if membership else None,
        "boards": [
            {"id": item.board_id, "title": item.board.title}
            for item in board_memberships
        ],
    }


def tokens_for(user: User) -> dict:
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        account = str(request.data.get("username") or request.data.get("account") or "").strip()
        password = str(request.data.get("password", ""))
        organization_id = request.data.get("organization_id")
        user = None
        if organization_id:
            membership = (
                Membership.objects.filter(organization_id=organization_id, account=account)
                .select_related("user")
                .first()
            )
            if membership is not None and membership.user.check_password(password):
                user = membership.user
            else:
                organization = membership.organization if membership else Organization.objects.filter(pk=organization_id).first()
                record_audit(
                    action="login_failed",
                    organization=organization,
                    message=f"Неудачный вход: {account}"[:300],
                    payload={"account": account},
                )
        else:
            user = authenticate(request, username=account, password=password)
        if user is None:
            if not organization_id:
                record_audit(
                    action="login_failed",
                    message=f"Неудачный вход: {account}"[:300],
                    payload={"account": account},
                )
            return Response({"detail": "Неверный логин или пароль"}, status=401)
        membership = user.memberships.select_related("organization").first()
        record_audit(
            actor=user,
            organization=membership.organization if membership else None,
            action="login",
            object_type="user",
            object_id=user.id,
            message=f"Вход: {user.display_name or user.username}",
        )
        return Response({"user": serialize_me(user), **tokens_for(user)})


class MeView(APIView):
    def get(self, request):
        return Response(serialize_me(request.user))
