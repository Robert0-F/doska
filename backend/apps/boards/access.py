from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import Membership

from .models import Board, BoardMember


def get_membership(user, board: Board) -> BoardMember | None:
    if not user or not user.is_authenticated:
        return None
    return BoardMember.objects.filter(board=board, user=user).first()


def is_org_admin(user, board: Board) -> bool:
    if not user or not user.is_authenticated:
        return False
    return Membership.objects.filter(
        user=user,
        organization_id=board.organization_id,
        is_admin=True,
    ).exists()


def require_member(user, board: Board) -> BoardMember:
    membership = get_membership(user, board)
    if membership is None:
        raise PermissionDenied("Вы не участник этой доски")
    return membership


def require_admin(user, board: Board) -> BoardMember:
    membership = require_member(user, board)
    if not is_org_admin(user, board):
        raise PermissionDenied("Структуру доски и правила меняет администратор организации")
    return membership
