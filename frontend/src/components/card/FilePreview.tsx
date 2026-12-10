import { useEffect, useState } from "react";
import { apiBlob } from "../../api";
import type { CardFile } from "../../types";

function extension(name: string): string {
  return name.split(".").pop()?.toLowerCase() ?? "";
}

export function FilePreview({ file, onClose }: { file: CardFile; onClose: () => void }) {
  const [url, setUrl] = useState("");
  const [html, setHtml] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const kind = extension(file.name);

  useEffect(() => {
    let alive = true;
    let objectUrl = "";
    setUrl("");
    setHtml("");
    setNote("");
    setError("");
    void (async () => {
      try {
        const blob = await apiBlob(`/api/files/${file.id}/`);
        if (!alive) return;
        if (kind === "png" || kind === "jpg" || kind === "jpeg" || kind === "pdf") {
          objectUrl = URL.createObjectURL(blob);
          setUrl(objectUrl);
          return;
        }
        if (kind === "docx") {
          const mammoth = await import("mammoth");
          const result = await mammoth.convertToHtml({ arrayBuffer: await blob.arrayBuffer() });
          if (alive) setHtml(result.value || "<p>В документе нет текста</p>");
          return;
        }
        if (kind === "xlsx") {
          const XLSX = await import("xlsx");
          const book = XLSX.read(await blob.arrayBuffer(), { type: "array" });
          const sheet = book.Sheets[book.SheetNames[0]];
          if (alive) setHtml(XLSX.utils.sheet_to_html(sheet));
          return;
        }
        objectUrl = URL.createObjectURL(blob);
        if (alive) {
          setUrl(objectUrl);
          setNote("Для старого формата Word или Excel доступно только скачивание.");
        }
      } catch (caught) {
        if (alive) setError(caught instanceof Error ? caught.message : "Не удалось открыть файл");
      }
    })();
    return () => {
      alive = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [file.id, kind]);

  return (
    <div className="preview-pane" onMouseDown={(event) => event.stopPropagation()}>
      <div className="preview-bar">
        <strong>{file.name}</strong>
        <button className="text-btn" type="button" onClick={onClose}>Закрыть</button>
      </div>
      {error ? <p className="form-error">{error}</p> : null}
      {note ? <p className="sub">{note}</p> : null}
      {url && (kind === "png" || kind === "jpg" || kind === "jpeg") ? <img src={url} alt={file.name} /> : null}
      {url && kind === "pdf" ? <iframe title={file.name} src={url} /> : null}
      {html ? <div className="preview-html" dangerouslySetInnerHTML={{ __html: html }} /> : null}
      {url && note ? <a href={url} download={file.name}>Скачать</a> : null}
    </div>
  );
}
