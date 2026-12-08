from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.workflow.views import call, respond_board

from .access import require_admin, require_member
from .card_ops import (
    add_checklist,
    add_checklist_item,
    add_comment,
    create_card,
    create_column,
    create_label,
    delete_column,
    rename_column,
    reorder_columns,
    update_card,
    update_checklist_item,
)
from .models import Board, Card, Checklist, ChecklistItem, Column
from .serialize import load_board, serialize_board


class BoardListView(APIView):
    def get(self, request):
        boards = (
            Board.objects.filter(members__user=request.user)
            .select_related("organization")
            .distinct()
            .order_by("id")
        )
        return Response(
            [
                {
                    "id": board.id,
                    "title": board.title,
                    "organization": board.organization.name,
                }
                for board in boards
            ]
        )


class BoardDetailView(APIView):
    def get(self, request, board_id: int):
        board = load_board(board_id)
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_member(request.user, board)
        return Response(serialize_board(board, request.user))


class ColumnCreateView(APIView):
    def post(self, request, board_id: int):
        board = Board.objects.filter(pk=board_id).first()
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_admin(request.user, board)

        def action():
            create_column(board, str(request.data.get("name", "")))

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board.id, request.user)


class ColumnReorderView(APIView):
    def post(self, request, board_id: int):
        board = Board.objects.filter(pk=board_id).first()
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_admin(request.user, board)

        def action():
            reorder_columns(board, request.data.get("ids"))

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board.id, request.user)


class ColumnDetailView(APIView):
    def patch(self, request, column_id: int):
        column = Column.objects.select_related("board").filter(pk=column_id).first()
        if column is None:
            return Response({"detail": "Колонка не найдена"}, status=404)
        require_admin(request.user, column.board)

        def action():
            rename_column(column, str(request.data.get("name", "")))

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(column.board_id, request.user)

    def delete(self, request, column_id: int):
        column = Column.objects.select_related("board").filter(pk=column_id).first()
        if column is None:
            return Response({"detail": "Колонка не найдена"}, status=404)
        require_admin(request.user, column.board)
        board_id = column.board_id

        def action():
            delete_column(column)

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board_id, request.user)


class CardCreateView(APIView):
    def post(self, request, board_id: int):
        board = Board.objects.filter(pk=board_id).first()
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_member(request.user, board)

        def action():
            create_card(
                user=request.user,
                board=board,
                column_id=request.data.get("column_id"),
                title=str(request.data.get("title", "")),
            )

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board.id, request.user)


class CardDetailView(APIView):
    def patch(self, request, card_id: int):
        card = Card.objects.select_related("column__board").filter(pk=card_id).first()
        if card is None:
            return Response({"detail": "Карточка не найдена"}, status=404)
        require_member(request.user, card.column.board)

        def action():
            update_card(user=request.user, card=card, data=request.data)

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(card.column.board_id, request.user)


class CommentCreateView(APIView):
    def post(self, request, card_id: int):
        card = Card.objects.select_related("column__board").filter(pk=card_id).first()
        if card is None:
            return Response({"detail": "Карточка не найдена"}, status=404)
        require_member(request.user, card.column.board)

        def action():
            add_comment(user=request.user, card=card, body=str(request.data.get("body", "")))

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(card.column.board_id, request.user)


class ChecklistCreateView(APIView):
    def post(self, request, card_id: int):
        card = Card.objects.select_related("column__board").filter(pk=card_id).first()
        if card is None:
            return Response({"detail": "Карточка не найдена"}, status=404)
        require_member(request.user, card.column.board)

        def action():
            add_checklist(card=card, title=str(request.data.get("title", "")))

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(card.column.board_id, request.user)


class ChecklistItemCreateView(APIView):
    def post(self, request, checklist_id: int):
        checklist = (
            Checklist.objects.select_related("card__column__board").filter(pk=checklist_id).first()
        )
        if checklist is None:
            return Response({"detail": "Список не найден"}, status=404)
        require_member(request.user, checklist.card.column.board)

        def action():
            add_checklist_item(checklist=checklist, text=str(request.data.get("text", "")))

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(checklist.card.column.board_id, request.user)


class ChecklistItemDetailView(APIView):
    def patch(self, request, item_id: int):
        item = (
            ChecklistItem.objects.select_related("checklist__card__column__board")
            .filter(pk=item_id)
            .first()
        )
        if item is None:
            return Response({"detail": "Пункт не найден"}, status=404)
        require_member(request.user, item.checklist.card.column.board)

        def action():
            update_checklist_item(item=item, data=request.data)

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(item.checklist.card.column.board_id, request.user)

    def delete(self, request, item_id: int):
        item = (
            ChecklistItem.objects.select_related("checklist__card__column__board")
            .filter(pk=item_id)
            .first()
        )
        if item is None:
            return Response({"detail": "Пункт не найден"}, status=404)
        require_member(request.user, item.checklist.card.column.board)
        board_id = item.checklist.card.column.board_id
        item.delete()
        return respond_board(board_id, request.user)


class LabelCreateView(APIView):
    def post(self, request, board_id: int):
        board = Board.objects.filter(pk=board_id).first()
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_member(request.user, board)

        def action():
            create_label(
                board=board,
                name=str(request.data.get("name", "")),
                color=str(request.data.get("color", "")),
            )

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board.id, request.user)
