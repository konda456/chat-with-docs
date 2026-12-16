import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Message, type Thread } from "./api";

const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

/** Chat list, the open chat and its messages. */
export function useChat() {
  const [threads, setThreads] = useState<Thread[]>([]);
  const [threadId, setThreadId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [pending, setPending] = useState<{ threadId: number | null; text: string } | null>(null);
  const [error, setError] = useState("");
  // Bumped each time a chat is opened. Async work compares it to see if the user moved on.
  const view = useRef(0);
  const openId = useRef<number | null>(null);

  const select = useCallback(async (id: number | null) => {
    const v = ++view.current;
    openId.current = id;
    setThreadId(id);
    setMessages([]);
    setError("");
    setLoading(id !== null);
    if (id === null) return;
    try {
      const t = await api.thread(id);
      if (view.current === v) setMessages(t.messages);
    } catch (e) {
      if (view.current === v) setError(errorText(e));
    } finally {
      if (view.current === v) setLoading(false);
    }
  }, []);

  useEffect(() => {
    api
      .threads()
      .then((t) => {
        setThreads(t);
        if (t.length && view.current === 0) select(t[0].id);
      })
      .catch((e) => setError(errorText(e)));
  }, [select]);

  /** Returns false when the question failed, so the caller can put it back in the box. */
  async function send(text: string, documentIds: number[]): Promise<boolean> {
    const v = threadId === null ? ++view.current : view.current;
    let id = threadId;
    setError("");
    setPending({ threadId: id, text });
    try {
      if (id === null) {
        id = (await api.createThread()).id;
        setPending({ threadId: id, text });
        if (view.current === v) {
          openId.current = id;
          setThreadId(id);
        }
      }
      const r = await api.ask(id, text, documentIds);
      if (view.current === v) setMessages((m) => [...m, r.user_message, r.assistant_message]);
      else if (openId.current === id) select(id); // Left and came back: reload instead of appending twice.
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setPending(null);
      api.threads().then(setThreads, () => {});
    }
  }

  async function remove(id: number) {
    try {
      await api.deleteThread(id);
      if (openId.current === id) select(null);
      setThreads(await api.threads());
    } catch (e) {
      setError(errorText(e));
    }
  }

  return { threads, threadId, messages, loading, pending, error, select, send, remove };
}
