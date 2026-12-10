from django.http import FileResponse
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Membership, Organization, Position
from apps.workflow.views import call, respond_board

from .access import require_admin, require_member
from .files import add_card_file, remove_card_file
from .card_ops import (
    archive_card,
    add_checklist,
    add_checklist_item,
    add_comment,
    create_card,
    create_column,
    create_label,
    delete_column,
    rename_column,
    refuse_archived,
    reorder_columns,
    update_card,
    update_checklist_item,
)
from .models import Board, Card, CardFile, Checklist, ChecklistItem, Column
from .serialize import load_board, serialize_board
from .studio import (
    create_board,
    create_colleague,
    create_position,
    register_organization,
    remove_board_member,
    remove_position,
    set_board_member,
)


class BoardListView(APIView):
    """Доски, в которых состоит вошедший."""
    def get(self, request):
        boards = (
            Board.objects.filter(members__user=request.user)
            .select_related("organization")
            .prefetch_related("members", "columns")
            .distinct()
            .order_by("id")
        )
        payload = []
        for board in boards:
            payload.append(
                {
                    "id": board.id,
                    "title": board.title,
                    "organization": board.organization.name,
                    "background": board.background,
                    "is_admin": Membership.objects.filter(
                        user=request.user,
                        organization=board.organization,
                        is_admin=True,
                    ).exists(),
                    "column_count": len(board.columns.all()),
                    "member_count": len(board.members.all()),
                }
            )
        return Response(payload)

    def post(self, request):
        def action():
            create_board(user=request.user, title=str(request.data.get("title", "")))

        failed = call(action)
        if failed is not None:
            return failed
        return self.get(request)


class BoardDetailView(APIView):
    def get(self, request, board_id: int):
        board = load_board(board_id)
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_member(request.user, board)
        return Response(serialize_board(board, request.user))


class BoardMemberView(APIView):
    def post(self, request, board_id: int):
        board = Board.objects.filter(pk=board_id).first()
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_member(request.user, board)

        def action():
            set_board_member(
                actor=request.user,
                board=board,
                user_id=request.data.get("user_id"),
            )

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board.id, request.user)


class BoardMemberDetailView(APIView):
    def delete(self, request, board_id: int, user_id: int):
        board = Board.objects.filter(pk=board_id).first()
        if board is None:
            return Response({"detail": "Доска не найдена"}, status=404)
        require_member(request.user, board)

        def action():
            remove_board_member(actor=request.user, board=board, user_id=user_id)

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board.id, request.user)


class PeopleView(APIView):
    def get(self, request):
        membership = Membership.objects.filter(user=request.user).select_related("organization").first()
        if membership is None:
            return Response([])
        people = (
            Membership.objects.filter(organization=membership.organization)
            .select_related("user__position")
            .order_by("user_id")
        )
        return Response([_person_payload(item.user, item) for item in people])

    def post(self, request):
        created: dict = {}

        def action():
            user = create_colleague(
                actor=request.user,
                first_name=str(request.data.get("first_name", "")),
                last_name=str(request.data.get("last_name", "")),
                username=str(request.data.get("username", "")),
                password=str(request.data.get("password", "")),
                position_id=request.data.get("position_id"),
            )
            created["user"] = user

        failed = call(action)
        if failed is not None:
            return failed
        user = created["user"]
        membership = Membership.objects.filter(user=user).first()
        return Response(_person_payload(user, membership), status=201)


def _person_payload(user, membership) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "account": membership.account if membership else "",
        "display_name": user.display_name or user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "position": user.position.name if user.position_id else "",
        "is_admin": bool(membership and membership.is_admin),
    }


class OrganizationListView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response([
            {"id": item.id, "name": item.name}
            for item in Organization.objects.order_by("name", "id")
        ])

    def post(self, request):
        created: dict = {}

        def action():
            organization, user = register_organization(
                name=str(request.data.get("name", "")),
                first_name=str(request.data.get("first_name", "")),
                last_name=str(request.data.get("last_name", "")),
                position_name=str(request.data.get("position_name", "")),
                account=str(request.data.get("account", "")),
                password=str(request.data.get("password", "")),
            )
            created["organization"] = organization
            created["user"] = user

        failed = call(action)
        if failed is not None:
            return failed
        from apps.accounts.views import serialize_me, tokens_for

        user = created["user"]
        return Response({"user": serialize_me(user), **tokens_for(user)}, status=201)


class OrganizationPeopleView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, organization_id: int):
        people = (
            Membership.objects.filter(organization_id=organization_id)
            .select_related("user__position")
            .order_by("user__first_name", "user_id")
        )
        return Response([
            {
                "id": item.user_id,
                "account": item.account,
                "display_name": item.user.display_name or item.account,
                "first_name": item.user.first_name,
                "last_name": item.user.last_name,
                "position": item.user.position.name if item.user.position_id else "",
            }
            for item in people
        ])


class PositionView(APIView):
    def get(self, request):
        membership = Membership.objects.filter(user=request.user).select_related("organization").first()
        if membership is None:
            return Response([])
        positions = Position.objects.filter(organization=membership.organization).order_by("name", "id")
        return Response([{"id": item.id, "name": item.name} for item in positions])

    def post(self, request):
        created: dict = {}

        def action():
            created["position"] = create_position(actor=request.user, name=str(request.data.get("name", "")))

        failed = call(action)
        if failed is not None:
            return failed
        position = created["position"]
        return Response({"id": position.id, "name": position.name}, status=201)


class PositionDetailView(APIView):
    def delete(self, request, position_id: int):
        def action():
            remove_position(actor=request.user, position_id=position_id)

        failed = call(action)
        if failed is not None:
            return failed
        return Response(status=204)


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

        def action():
            refuse_archived(item.checklist.card)
            item.delete()

        failed = call(action)
        if failed is not None:
            return failed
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


class CardArchiveView(APIView):
    def post(self, request, card_id: int):
        card = Card.objects.select_related("column__board").filter(pk=card_id).first()
        if card is None:
            return Response({"detail": "Карточка не найдена"}, status=404)
        require_member(request.user, card.column.board)
        board_id = card.column.board_id

        def action():
            archive_card(user=request.user, card=card)

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board_id, request.user)


class CardFileCreateView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, card_id: int):
        card = Card.objects.select_related("column__board").filter(pk=card_id).first()
        if card is None:
            return Response({"detail": "Карточка не найдена"}, status=404)
        require_member(request.user, card.column.board)

        def action():
            add_card_file(
                user=request.user,
                card=card,
                field_key=str(request.data.get("field_key", "")),
                upload=request.FILES.get("file"),
            )

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(card.column.board_id, request.user)


class CardFileDetailView(APIView):
    def get(self, request, file_id: int):
        item = CardFile.objects.select_related("card__column__board").filter(pk=file_id).first()
        if item is None:
            return Response({"detail": "Файл не найден"}, status=404)
        require_member(request.user, item.card.column.board)
        handle = item.stored.open("rb")
        return FileResponse(handle, content_type=item.content_type, filename=item.original_name)

    def delete(self, request, file_id: int):
        item = CardFile.objects.select_related("card__column__board").filter(pk=file_id).first()
        if item is None:
            return Response({"detail": "Файл не найден"}, status=404)
        board_id = item.card.column.board_id
        require_member(request.user, item.card.column.board)

        def action():
            remove_card_file(user=request.user, card_file=item)

        failed = call(action)
        if failed is not None:
            return failed
        return respond_board(board_id, request.user)
