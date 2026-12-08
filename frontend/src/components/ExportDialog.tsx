import { Check, Clipboard, Download, FileCode2, X } from "lucide-react";
import { Dialog, Tabs } from "radix-ui";
import { useEffect, useRef, useState } from "react";
import type {
  ExportRequest,
  ExportResponse,
  HarnessDefinition,
} from "@/generated/harness-builder";
import { fetchExport } from "@/lib/catalog";
import { update, useWorkbench } from "@/lib/store";
import { Button, Code, IconButton, TabList } from "./ui/controls";

const formats = [
  ["markdown", "Markdown"],
  ["python", "Python"],
  ["json", "JSON"],
] as const;
type Format = ExportRequest["format"];
const explanations = {
  markdown:
    "A specification to read, with a checklist for rebuilding this harness elsewhere.",
  python:
    "A script that rebuilds this harness with the harness-builder library and runs as it is.",
  json: "The definition itself, which Harness Builder loads back.",
};
export function ExportDialog({
  definition,
}: {
  definition: HarnessDefinition;
}) {
  const open = useWorkbench((s) => s.exportOpen);
  const [format, setFormat] = useState<Format>("markdown"),
    [attempts, retry] = useState<Partial<Record<Format, number>>>({}),
    [file, setFile] = useState<ExportResponse | null>(null),
    [error, setError] = useState(""),
    [copied, setCopied] = useState(false);
  const cacheKey = `${format}/${attempts[format] ?? 0}`;
  const cachedDefinition = useRef(definition);
  const opener = useRef<HTMLElement | null>(null);
  const cache = useRef(new Map<string, Promise<ExportResponse>>());
  useEffect(() => {
    if (!open) return;
    let active = true;
    setFile(null);
    setError("");
    setCopied(false);
    if (cachedDefinition.current !== definition) {
      cache.current.clear();
      cachedDefinition.current = definition;
    }
    let req = cache.current.get(cacheKey);
    if (!req) {
      req = fetchExport(definition, format);
      cache.current.set(cacheKey, req);
    }
    req.then(
      (value) => {
        if (active) setFile(value);
      },
      (reason) => {
        cache.current.delete(cacheKey);
        if (active)
          setError(reason instanceof Error ? reason.message : "Export failed.");
      },
    );
    return () => {
      active = false;
    };
  }, [open, format, definition, cacheKey]);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);
  const download = () => {
    if (!file) return;
    const url = URL.createObjectURL(
      new Blob([file.content], { type: file.media_type }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = file.filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(exportOpen) => update({ exportOpen })}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className="dialog"
          onOpenAutoFocus={() => {
            opener.current =
              document.activeElement instanceof HTMLElement
                ? document.activeElement
                : null;
          }}
          onCloseAutoFocus={(e) => {
            if (opener.current?.isConnected) {
              e.preventDefault();
              opener.current.focus();
            }
          }}
        >
          <div className="panel-title">
            <FileCode2 size={18} />
            <Dialog.Title>Export {definition.name}</Dialog.Title>
            <Dialog.Close asChild>
              <IconButton label="Close export">
                <X />
              </IconButton>
            </Dialog.Close>
          </div>
          <Tabs.Root
            value={format}
            onValueChange={(v) => setFormat(v as Format)}
          >
            <TabList label="Export format" items={formats} />
            <Tabs.Content value={format}>
              <Dialog.Description>{explanations[format]}</Dialog.Description>
              {error ? (
                <div role="alert">
                  {error}{" "}
                  <Button
                    onClick={() => {
                      setError("");
                      retry((previous) => ({
                        ...previous,
                        [format]: (previous[format] ?? 0) + 1,
                      }));
                    }}
                  >
                    Try again
                  </Button>
                </div>
              ) : file?.format === format ? (
                <>
                  <h3>{file.filename}</h3>
                  <Code value={file.content} />
                </>
              ) : (
                <p>Loading export…</p>
              )}
            </Tabs.Content>
          </Tabs.Root>
          <div className="dialog-actions">
            <Button
              disabled={file?.format !== format}
              onClick={async () => {
                if (!file) return;
                try {
                  await navigator.clipboard.writeText(file.content);
                  setCopied(true);
                } catch {
                  setError("The clipboard could not be accessed.");
                }
              }}
            >
              {copied ? <Check /> : <Clipboard />}
              {copied ? "Copied" : "Copy"}
            </Button>
            <Button
              className="primary"
              disabled={file?.format !== format}
              onClick={download}
            >
              <Download />
              Download
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
