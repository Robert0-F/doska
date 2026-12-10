import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { Member } from "../types";
import { personCaption, personName } from "../people";
import { ConfirmDialog } from "./ConfirmDialog";

export function PeopleList({
  members,
  selected,
  disabled,
  placeholder,
  single,
  hideEmpty,
  readOnly,
  onChange,
}: {
  members: Member[];
  selected: number[];
  disabled?: boolean;
  placeholder: string;
  single?: boolean;
  hideEmpty?: boolean;
  readOnly?: boolean;
  onChange: (next: number[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pending, setPending] = useState<Member | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const needle = query.trim().toLowerCase();
  const chosen = selected
    .map((id) => members.find((member) => member.id === id))
    .filter((member): member is Member => Boolean(member));
  const matches = useMemo(() => {
    return members.filter((member) => {
      if (selected.includes(member.id)) return false;
      if (!needle) return true;
      const haystack = [
        personName(member),
        member.display_name,
        member.position,
        member.first_name,
        member.last_name,
      ].join(" ").toLowerCase();
      return haystack.includes(needle);
    });
  }, [members, needle, selected]);

  useEffect(() => {
    setActive(0);
  }, [needle, open]);

  useEffect(() => {
    function onPointer(event: MouseEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, []);

  useEffect(() => {
    if (!open) return;
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      setOpen(false);
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open]);

  function pick(person: Member) {
    onChange(single ? [person.id] : [...selected, person.id]);
    setQuery("");
    setOpen(false);
  }

  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      if (open) event.stopPropagation();
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActive((index) => (matches.length ? Math.min(matches.length - 1, index + 1) : 0));
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActive((index) => Math.max(0, index - 1));
      return;
    }
    if (event.key === "Enter" && open && matches[active]) {
      event.preventDefault();
      pick(matches[active]);
    }
  }

  if (readOnly) {
    if (!chosen.length) return null;
    return (
      <div className="people-pick">
        <ul>
          {chosen.map((person) => (
            <li key={person.id}>
              <span>{personCaption(person)}</span>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className="people-pick" ref={root}>
      {chosen.length ? (
        <ul>
          {chosen.map((person) => (
            <li key={person.id}>
              <span>{personCaption(person)}</span>
              <button
                type="button"
                className="text-btn"
                disabled={disabled}
                onClick={() => setPending(person)}
              >
                убрать
              </button>
            </li>
          ))}
        </ul>
      ) : hideEmpty ? null : <p className="sub">Пока никого</p>}
      <div className="people-combo">
        <div className="people-combo-field">
          <input
            value={query}
            placeholder={placeholder}
            disabled={disabled}
            role="combobox"
            aria-expanded={open}
            aria-autocomplete="list"
            onFocus={() => { if (!disabled) setOpen(true); }}
            onKeyDown={onKey}
            onChange={(event) => {
              setQuery(event.target.value);
              setOpen(true);
            }}
          />
          <button
            type="button"
            className="chevron"
            aria-label="Показать список"
            disabled={disabled}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => setOpen((value) => !value)}
          >
            ▾
          </button>
        </div>
        {open && !disabled ? (
          <div className="people-menu" role="listbox">
            {matches.length ? matches.map((person, index) => (
              <button
                key={person.id}
                type="button"
                role="option"
                className={index === active ? "is-active" : undefined}
                onMouseDown={(event) => event.preventDefault()}
                onMouseEnter={() => setActive(index)}
                onClick={() => pick(person)}
              >
                <strong>{personName(person)}</strong>
                {person.position ? <span>{person.position}</span> : null}
              </button>
            )) : <p className="sub">Никого не нашлось</p>}
          </div>
        ) : null}
      </div>
      {pending ? (
        <ConfirmDialog
          title="Убрать человека"
          body={`Убрать ${personCaption(pending)} из списка?`}
          confirmLabel="Убрать"
          onCancel={() => setPending(null)}
          onConfirm={() => {
            onChange(selected.filter((id) => id !== pending.id));
            setPending(null);
          }}
        />
      ) : null}
    </div>
  );
}
