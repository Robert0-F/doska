export type FieldType = "text" | "money" | "boolean" | "file";
export type FieldValue = string | number | boolean | null;

export interface UserBrief {
  id: number;
  username: string;
  display_name: string;
  first_name?: string;
  last_name?: string;
  position?: string;
}

export interface Member extends UserBrief {}

export interface Label {
  id: number;
  name: string;
  color: string;
}

export interface BoardField {
  id: number;
  key: string;
  label: string;
  field_type: FieldType;
  position: number;
  editor_user_ids: number[];
  column_ids: number[];
  unlock_conditions: Condition[];
  show_on_card: boolean;
}

export type Condition =
  | { type: "field_filled"; field: string }
  | { type: "flag"; field: string }
  | { type: "money_gt"; field: string; value: number }
  | { type: "money_lte"; field: string; value: number }
  | { type: "checklist_done" }
  | { type: "assignee_set" }
  | { type: "due_set" }
  | { type: "label_set" };

export interface BoardCard {
  id: number;
  title: string;
  organization: string;
  background: string;
  is_admin: boolean;
  column_count: number;
  member_count: number;
}

export interface Person {
  id: number;
  username: string;
  account: string;
  display_name: string;
  first_name?: string;
  last_name?: string;
  position?: string;
  is_admin: boolean;
}

export interface OrgPreview {
  id: number;
  name: string;
}

export interface OrgPerson {
  id: number;
  account: string;
  display_name: string;
  first_name?: string;
  last_name?: string;
  position?: string;
}

export interface JobTitle {
  id: number;
  name: string;
}

export interface CardFile {
  id: number;
  field_key: string;
  name: string;
  size: number;
  content_type: string;
}

export interface ApprovalMark {
  role: string;
  user_id: number | null;
  display_name: string;
}

export interface ChecklistItem {
  id: number;
  text: string;
  done: boolean;
  position: number;
}

export interface Checklist {
  id: number;
  title: string;
  position: number;
  items: ChecklistItem[];
}

export interface Comment {
  id: number;
  body: string;
  created_at: string;
  author: UserBrief | null;
}

export interface Activity {
  id: number;
  kind: string;
  payload: Record<string, unknown>;
  created_at: string;
  actor: UserBrief | null;
}

export interface Card {
  id: number;
  code: string;
  title: string;
  description: string;
  position: number;
  due_date: string | null;
  created_at: string | null;
  archived_at: string | null;
  archived_column_name: string;
  field_values: Record<string, FieldValue>;
  assignee_ids: number[];
  label_ids: number[];
  checklists: Checklist[];
  comments: Comment[];
  activities: Activity[];
  approvals: ApprovalMark[];
  files: CardFile[];
}

export interface Column {
  id: number;
  name: string;
  position: number;
  color: string;
  cards: Card[];
}

export interface Transition {
  id: number;
  from_column: number;
  to_column: number;
  allowed_user_ids: number[];
  require_comment: boolean;
  required_fields: string[];
  conditions: Condition[];
  approval_user_ids: number[];
}

export interface Board {
  id: number;
  title: string;
  background: string;
  organization: string;
  is_admin: boolean;
  archive_enabled: boolean;
  archive_user_ids: number[];
  archive_viewer_ids: number[];
  can_archive: boolean;
  can_view_archive: boolean;
  archive: Card[];
  members: Member[];
  labels: Label[];
  fields: BoardField[];
  columns: Column[];
  transitions: Transition[];
}

export interface Me {
  id: number;
  username: string;
  account: string;
  display_name: string;
  first_name?: string;
  last_name?: string;
  position?: string;
  is_admin: boolean;
  organization: string | null;
  organization_id: number | null;
  boards: { id: number; title: string }[];
}

export interface MoveRequest {
  cardId: number;
  columnId: number;
  position: number;
  comment?: string;
}
