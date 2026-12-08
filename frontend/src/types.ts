export type Role =
  | "admin"
  | "warehouse"
  | "plant_director"
  | "director"
  | "accountant"
  | "worker";

export type FieldType = "text" | "money" | "boolean";
export type FieldValue = string | number | boolean | null;

export interface UserBrief {
  id: number;
  username: string;
  display_name: string;
}

export interface Member extends UserBrief {
  role: Role;
}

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
}

export type Condition =
  | { type: "field_filled"; field: string }
  | { type: "flag"; field: string }
  | { type: "money_gt"; field: string; value: number }
  | { type: "money_lte"; field: string; value: number }
  | { type: "checklist_done" };

export interface ApprovalMark {
  role: Role;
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
  field_values: Record<string, FieldValue>;
  assignee_ids: number[];
  label_ids: number[];
  checklists: Checklist[];
  comments: Comment[];
  activities: Activity[];
  approvals: ApprovalMark[];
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
  allowed_roles: Role[];
  require_comment: boolean;
  required_fields: string[];
  conditions: Condition[];
  approval_roles: Role[];
}

export interface Board {
  id: number;
  title: string;
  background: string;
  organization: string;
  my_role: Role;
  members: Member[];
  labels: Label[];
  fields: BoardField[];
  columns: Column[];
  transitions: Transition[];
}

export interface Me {
  id: number;
  username: string;
  display_name: string;
  role: Role | null;
  organization: string | null;
  boards: { id: number; title: string; role: Role }[];
}

export interface MoveRequest {
  cardId: number;
  columnId: number;
  position: number;
  comment?: string;
}
