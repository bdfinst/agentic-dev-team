import { createContext, memo, useCallback, useEffect, useMemo, useState } from "react";

/** A notification bell: a live feed, desktop alerts and a badge that follows the tab's visibility. */

interface Notice {
  id: string;
  title: string;
  read: boolean;
}

interface Store {
  getState: () => Notice[];
  subscribe: (listener: () => void) => () => void;
}

interface Props {
  store: Store;
  feedUrl: string;
  userId: string;
  onOpen: (id: string) => void;
}

const BadgeContext = createContext({ unread: 0 });

const NoticeItem = memo(function NoticeItem({ notice, onOpen }: { notice: Notice; onOpen: (id: string) => void }) {
  return (
    <li style={{ fontWeight: notice.read ? "normal" : "bold" }} onClick={() => onOpen(notice.id)}>
      {notice.title}
    </li>
  );
});

export function NotificationCenter({ store, feedUrl, userId, onOpen }: Props) {
  const [stored, setStored] = useState<Notice[]>(store.getState());
  const [pushed, setPushed] = useState<Notice[]>([]);
  const [visible, setVisible] = useState(!document.hidden);
  const [pollCount, setPollCount] = useState(0);
  const [dismissed, setDismissed] = useState<string[]>([]);

  const notices = useMemo(() => [...pushed, ...stored], [pushed, stored]);

  useEffect(() => {
    const unsubscribe = store.subscribe(() => setStored(store.getState()));
    return unsubscribe;
  }, [store]);

  useEffect(() => {
    const source = new EventSource(`${feedUrl}?user=${userId}`);
    source.onmessage = (event) => {
      const notice: Notice = JSON.parse(event.data);
      setPushed((prev) => [notice, ...prev]);
    };
    return () => {
      source.close();
    };
  }, [feedUrl, userId]);

  useEffect(() => {
    const onChange = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, []);

  useEffect(() => {
    if (!visible) return;
    const id = setInterval(() => {
      setPollCount((n) => n + 1);
    }, 30000);
    return () => clearInterval(id);
  }, [visible]);

  useEffect(() => {
    if (pollCount === 0) return;
    fetch(`/api/notices/sync?user=${userId}&n=${pollCount}`);
  }, [pollCount, userId]);

  useEffect(() => {
    setDismissed((ids) => ids.filter((id) => notices.some((n) => n.id === id)));
  }, [notices]);

  const unread = useMemo(() => notices.filter((n) => !n.read).length, [notices]);
  if (unread > 99 && dismissed.length === 0) setDismissed(notices.slice(99).map((n) => n.id));
  const shown = useMemo(() => notices.filter((n) => !dismissed.includes(n.id)), [notices, dismissed]);
  const badge = useMemo(() => ({ unread }), [unread]);
  const handleOpen = useCallback(
    (id: string) => {
      setDismissed((ids) => [...ids, id]);
      onOpen(id);
    },
    [onOpen],
  );

  useEffect(() => {
    document.title = unread > 0 ? `(${unread}) Inbox` : "Inbox";
  }, [unread]);

  return (
    <BadgeContext.Provider value={badge}>
      <h2>Notifications ({unread})</h2>
      <ul>
        {shown.map((n) => (
          <NoticeItem key={n.id} notice={n} onOpen={handleOpen} />
        ))}
      </ul>
    </BadgeContext.Provider>
  );
}
