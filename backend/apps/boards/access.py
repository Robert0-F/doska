from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import Role

from .models import Board, BoardMember


def get_membership(user, board: Board) -> BoardMember | None:
    if not user or not user.is_authenticated:
        return None
    return BoardMember.objects.filter(board=board, user=user).first()


def require_member(user, board: Board) -> BoardMember:
    membership = get_membership(user, board)
    if membership is None:
        raise PermissionDenied("Вы не участник этой доски")
    return membership


def require_admin(user, board: Board) -> BoardMember:
    membership = require_member(user, board)
    if membership.role != Role.ADMIN:
        raise PermissionDenied("Структуру доски и правила меняет администратор")
    return membership
