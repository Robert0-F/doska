const COLORS = ["#0c6e9b", "#1f7a4d", "#b85c00", "#5e4db2", "#ae2e24", "#44546f"];

function colorFor(name: string): string {
  const code = [...name].reduce((sum, char) => sum + char.charCodeAt(0), 0);
  return COLORS[code % COLORS.length];
}

export function Avatar({ name, size = 28 }: { name: string; size?: number }) {
  return (
    <span
      className="avatar"
      title={name}
      style={{ width: size, height: size, background: colorFor(name), fontSize: size < 26 ? 11 : 13 }}
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}
