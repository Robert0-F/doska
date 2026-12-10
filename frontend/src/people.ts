export function personName(person: {
  first_name?: string;
  last_name?: string;
  display_name: string;
}): string {
  const full = [person.first_name, person.last_name].filter(Boolean).join(" ").trim();
  return full || person.display_name;
}

export function personCaption(person: {
  first_name?: string;
  last_name?: string;
  display_name: string;
  position?: string;
}): string {
  const name = personName(person);
  return person.position ? `${name} · ${person.position}` : name;
}
