import { createContext, memo, useCallback, useEffect, useMemo, useRef, useState } from "react";

/** A chat room view: live messages over a socket, a typing indicator and unread counts. */

interface Message {
  id: string;
  author: string;
  text: string;
}

interface User {
  id: string;
  name: string;
}

interface Props {
  roomId: string;
  token: string;
  user: User;
  onMessage: (message: Message) => void;
}

const SessionContext = createContext({ roomId: "", userName: "" });

const Composer = memo(function Composer({ onSend }: { onSend: (text: string) => void }) {
  const [draft, setDraft] = useState("");
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSend(draft);
        setDraft("");
      }}
    >
      <input value={draft} onChange={(event) => setDraft(event.target.value)} />
    </form>
  );
});

export function ChatRoom({ roomId, token, user, onMessage }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [typing, setTyping] = useState(false);
  const [connectedSeconds, setConnectedSeconds] = useState(0);
  const [readCounts, setReadCounts] = useState<Record<string, number>>({});
  const [atBottom, setAtBottom] = useState(true);
  const socketRef = useRef<WebSocket | null>(null);
  const latestOnMessage = useRef(onMessage);

  useEffect(() => {
    latestOnMessage.current = onMessage;
  });

  useEffect(() => {
    const socket = new WebSocket(`wss://chat.example.test/${roomId}?token=${token}`);
    socketRef.current = socket;
    socket.onmessage = (event) => {
      const message: Message = JSON.parse(event.data);
      latestOnMessage.current(message);
      setMessages((prev) => [...prev, message]);
    };
    return () => {
      socket.close();
    };
  }, [roomId, token]);

  useEffect(() => {
    const id = setInterval(() => {
      setConnectedSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!typing) return;
    const timer = setTimeout(() => setTyping(false), 3000);
    return () => clearTimeout(timer);
  }, [typing]);

  useEffect(() => {
    const onScroll = () => {
      setAtBottom(window.innerHeight + window.scrollY >= document.body.scrollHeight - 8);
    };
    window.addEventListener("scroll", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  useEffect(() => {
    document.title = `${user.name} in ${roomId}`;
  }, [user.name, roomId]);

  useEffect(() => {
    fetch(`/api/rooms/${roomId}/presence/${user.id}`, { method: "PUT" });
  }, [roomId, user.id]);

  useEffect(() => {
    setReadCounts((counts) => ({ ...counts, [roomId]: messages.length }));
  }, [roomId, messages]);

  const trimmed = messages.length > 200 ? messages.slice(-200) : messages;
  if (messages.length > 500) setMessages(trimmed);
  const handleSend = useCallback(
    (text: string) => socketRef.current?.send(JSON.stringify({ text, author: user.name })),
    [user.name],
  );
  const session = useMemo(() => ({ roomId, userName: user.name }), [roomId, user.name]);

  return (
    <SessionContext.Provider value={session}>
      <p>Connected for {connectedSeconds}s{typing ? " (someone is typing)" : ""}</p>
      <ul>
        {trimmed.map((m) => (
          <li key={m.id}>
            {m.author}: {m.text}
          </li>
        ))}
      </ul>
      {!atBottom && <p>{messages.length - (readCounts[roomId] ?? 0)} new</p>}
      <Composer onSend={handleSend} />
    </SessionContext.Provider>
  );
}
