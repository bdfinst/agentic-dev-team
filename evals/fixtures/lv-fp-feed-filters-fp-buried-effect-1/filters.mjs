// Filters and sorters for a news feed. They return new lists and objects.

const PINNED_TOPICS = ["announcements", "outages"];
const MUTED_AUTHORS = ["bot-digest", "bot-weekly"];

export function withPinned(extra) {
  return [...PINNED_TOPICS, ...extra];
}

export function appendPost(posts, post) {
  return [...posts, post];
}

export function newestPosts(posts) {
  return [...posts].sort((a, b) => b.postedAt - a.postedAt);
}

export function oldestFirst(posts) {
  return [...posts].reverse();
}

export function removePost(posts, index) {
  return [...posts.slice(0, index), ...posts.slice(index + 1)];
}

export function nextPage(posts, size) {
  const page = posts.slice(0, size);
  const rest = posts.slice(size);
  return { page, rest };
}

export function markRead(post) {
  return { ...post, read: true };
}

export function withoutBody(post) {
  const { body: _body, ...summary } = post;
  return summary;
}

export function withPrefs(base, prefs) {
  return { ...base, ...prefs };
}

export function isMuted(post) {
  console.log("mute check", post.author);
  return MUTED_AUTHORS.includes(post.author);
}

export function visiblePosts(posts) {
  return posts.filter((post) => !isMuted(post));
}

export function unreadCount(posts) {
  const unread = posts.filter((post) => !post.read);
  return unread.length;
}

export function isFresh(post, now) {
  return now - post.postedAt < 86_400_000;
}

export function headline(post) {
  return post.title.toUpperCase();
}

export function headlines(posts) {
  return posts.map(headline);
}

export function shortTitle(title) {
  const trimmed = title.trim();
  return trimmed.length > 60 ? `${trimmed.slice(0, 57)}...` : trimmed;
}
