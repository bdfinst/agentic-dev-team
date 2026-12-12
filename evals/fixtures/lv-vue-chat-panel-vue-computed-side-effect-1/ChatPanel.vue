<!-- Support chat panel: message list, unread badge and a socket that follows the open ticket. -->
<template>
  <section>
    <h2>{{ summary }}</h2>
    <p v-if="typingLabel">{{ typingLabel }}</p>
    <ul>
      <li v-for="message in visibleMessages" :key="message.id" :class="{ selected: message.id === selected }" @click="select(message.id)">
        {{ message.author }}: {{ message.text }}
      </li>
    </ul>
    <input v-model="draft" :disabled="!connected" @keyup.enter="send" />
    <button :disabled="!canSend" @click="send">Send</button>
    <label><input type="range" min="0" max="10" :value="settings.sound.volume" @input="setVolume(Number($event.target.value))" /> Volume</label>
  </section>
</template>

<script lang="ts">
import { defineComponent } from "vue";
import { mapState } from "vuex";
import { bus, openSocket } from "./chatApi";

interface Message {
  id: string;
  author: string;
  text: string;
  internal: boolean;
}

export default defineComponent({
  name: "ChatPanel",
  props: {
    ticketId: { type: String, required: true },
  },
  data() {
    return {
      messages: [] as Message[],
      draft: "",
      unread: 0,
      selected: null as string | null,
      connected: false,
      lastReadAt: 0,
      typingUsers: [] as string[],
      socket: null as WebSocket | null,
      settings: { notify: true, sound: { enabled: true, volume: 5 } },
    };
  },
  computed: {
    ...mapState(["agent"]),
    visibleMessages(): Message[] {
      return this.messages.filter((message) => !message.internal || this.agent.isStaff);
    },
    summary(): string {
      return `${this.messages.length} messages, ${this.unread} unread`;
    },
    typingLabel(): string {
      return this.typingUsers.length > 0 ? `${this.typingUsers.join(", ")} typing` : "";
    },
    canSend(): boolean {
      fetch("/api/chat/can-send-check", { method: "POST" });
      return this.connected && this.draft.trim().length > 0;
    },
  },
  watch: {
    ticketId: { handler: "reconnect", immediate: true },
    settings: { handler: "persistSettings", deep: true },
  },
  mounted() {
    window.addEventListener("focus", this.markRead);
    bus.on("ticket:closed", this.onClosed);
  },
  beforeUnmount() {
    window.removeEventListener("focus", this.markRead);
    bus.off("ticket:closed", this.onClosed);
    this.socket?.close();
  },
  methods: {
    reconnect() {
      this.socket?.close();
      this.socket = openSocket(this.ticketId);
      this.socket.onopen = () => {
        this.connected = true;
      };
      this.socket.onmessage = (event) => {
        const message: Message = JSON.parse(event.data);
        this.$store.commit("addMessage", message);
        this.messages = [...this.messages, message];
        this.unread += 1;
      };
    },
    send() {
      if (!this.canSend) return;
      this.socket?.send(JSON.stringify({ text: this.draft }));
      this.draft = "";
    },
    markRead() {
      this.unread = 0;
      this.lastReadAt = Date.now();
      this.$store.commit("clearUnread");
    },
    select(id: string) {
      this.selected = id;
    },
    onTyping(names: string[]) {
      this.typingUsers = names;
    },
    onClosed(ticketId: string) {
      if (ticketId === this.ticketId) this.connected = false;
    },
    setVolume(volume: number) {
      this.settings.sound.volume = volume;
    },
    persistSettings(next: unknown) {
      localStorage.setItem("chat-settings", JSON.stringify(next));
    },
  },
});
</script>
