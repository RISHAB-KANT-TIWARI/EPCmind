import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import mammoth from "mammoth";

export default function FileViewer() {
  const { documentId } = useParams();
  const [content, setContent] = useState(null);
  const [type, setType] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";
    let cancelled = false;
    let objectUrl;

    async function loadFile() {
      try {
        const response = await fetch(`${API_BASE}/documents/${documentId}/file`);
        if (!response.ok) throw new Error("Could not load this file.");
        const contentType = response.headers.get("content-type") || "";
        if (contentType.includes("application/json")) {
          const result = await response.json();
          throw new Error(result.message || "Could not load this file.");
        }

        if (
          contentType.includes("sheet") ||
          contentType.includes("csv") ||
          contentType.includes("excel")
        ) {
          await response.body?.cancel();
          const contentResponse = await fetch(
            `${API_BASE}/documents/${documentId}/content`,
          );
          if (!contentResponse.ok) throw new Error("Could not load spreadsheet content.");
          const result = await contentResponse.json();
          if (typeof result.text !== "string") {
            throw new Error(result.message || "Spreadsheet content is unavailable.");
          }
          if (!cancelled) {
            setType("text");
            setContent(result.text);
          }
          return;
        }

        const blob = await response.blob();
        if (contentType.includes("pdf") || contentType.includes("image")) {
          if (!cancelled) {
            setType("native");
            objectUrl = URL.createObjectURL(blob);
            setContent(objectUrl);
          }
        } else if (contentType.includes("word") || contentType.includes("document")) {
          const result = await mammoth.convertToHtml({
            arrayBuffer: await blob.arrayBuffer(),
          });
          if (!cancelled) {
            setType("html");
            setContent(result.value);
          }
        } else if (!cancelled) {
          setType("native");
          objectUrl = URL.createObjectURL(blob);
          setContent(objectUrl);
        }
      } catch (loadError) {
        if (!cancelled) setError(loadError.message);
      }
    }

    loadFile();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [documentId]);

  if (error) return <div className="p-6 text-sm text-red-600">{error}</div>;
  if (content === null) return <div className="p-6 text-sm">Loading…</div>;
  if (type === "native") return <iframe src={content} className="w-full h-screen" title="file" />;
  if (type === "text") return <pre className="p-6 overflow-auto whitespace-pre-wrap">{content}</pre>;
  return <div className="p-6 overflow-auto" dangerouslySetInnerHTML={{ __html: content }} />;
}