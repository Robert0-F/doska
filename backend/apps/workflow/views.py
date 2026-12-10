from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.boards.access import require_admin, require_member
from apps.boards.card_ops import CardError
from apps.boards.models import Board
from apps.boards.serialize import load_board, serialize_board

from .services import MoveError, WorkflowError, approve_card, move_card, replace_workflow


def board_or_404(board_id: int):
    board = Board.objects.filter(pk=board_id).first()
    if board is None:
        return None
    return board


def respond_board(board_id: int, user):
    loaded = load_board(board_id)
    return Response(serialize_board(loaded, user))


def call(action):
    try:
        action()
    except CardError as exc:
        return Response({"detail": exc.message, "code": exc.code}, status=exc.status)
    except MoveError as exc:
        return Response({"detail": exc.message, "code": exc.code}, status=exc.status)
    except WorkflowError as exc:
        return Response({"detail": exc.message, "code": exc.code}, status=exc.status)
    except PermissionDenied as exc:
        detail = exc.detail
        if isinstance(detail, list):
            detail = detail[0]
        return Response({"detail": str(detail), "code": "forbidden"}, status=403)
    return None


class WorkflowView(APIView):
    def put(self, request, board_id: int):
        board = board_or_404(board_id)
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_admin(request.user, board)

        def action():
            replace_workflow(
                board,
                request.data.get("fields"),
                request.data.get("transitions"),
                actor=request.user,
                archive=request.data.get("archive"),
            )

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board.id, request.user)


class CardMoveView(APIView):
    def post(self, request, card_id: int):
        from apps.boards.models import Card

        card = Card.objects.select_related("column__board").filter(pk=card_id).first()
        if card is None:
            return Response({"detail": "Карточка не найдена"}, status=404)
        require_member(request.user, card.column.board)
        column_id = request.data.get("column_id")
        if column_id is None:
            return Response({"detail": "Не выбрана колонка", "code": "bad_position"}, status=400)

        def action():
            move_card(
                user=request.user,
                card_id=card.id,
                to_column_id=column_id,
                position=request.data.get("position", 0),
                comment=str(request.data.get("comment") or ""),
            )

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(card.column.board_id, request.user)


class CardApproveView(APIView):
    def post(self, request, card_id: int):
        from apps.boards.models import Card

        card = Card.objects.select_related("column__board").filter(pk=card_id).first()
        if card is None:
            return Response({"detail": "Карточка не найдена"}, status=404)
        require_member(request.user, card.column.board)

        def action():
            approve_card(user=request.user, card_id=card.id)

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(card.column.board_id, request.user)
