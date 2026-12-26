"use client";

import { ArrowLeft, MessageSquare } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Empty, Failed, Loading } from "@/components/PageState";
import { Message } from "@/components/Message";
import { PageTitle } from "@/components/PageTitle";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { day } from "@/lib/format";
import { cn } from "@/lib/utils";

// Change this to false when the conversation endpoints are ready.
const USE_SAMPLE_CHAT = true;
const POLL_INTERVAL = 5000;

type Conversation = {
  organizer_id: string;
  name: string;
  org: string;
  waiting: boolean;
  last: string;
  at: string;
};

type ChatMessage = {
  id: number;
  sender: "organizer" | "staff" | "bot";
  who: string;
  kind: string;
  body: string;
  needs_reply: boolean;
  delivery: string;
  at: string;
};

const SAMPLE_CONVERSATIONS: Conversation[] = [
  {
    organizer_id: "2a000000-0000-0000-0000-000000000001",
    name: "Nary Sim",
    org: "Coast Live Events",
    waiting: true,
    last: "Can we add a booth near the main stage?",
    at: "2027-02-14T10:02:00+07:00",
  },
];

const SAMPLE_MESSAGES: ChatMessage[] = [
  {
    id: 5,
    sender: "organizer",
    who: "Nary",
    kind: "message",
    body: "Can we add a booth near the main stage?",
    needs_reply: true,
    delivery: "sent",
    at: "2027-02-14T10:02:00+07:00",
  },
];

function sortConversations(conversations: Conversation[]) {
  return [...conversations].sort((a, b) => {
    if (a.waiting !== b.waiting) return a.waiting ? -1 : 1;
    return new Date(b.at).getTime() - new Date(a.at).getTime();
  });
}

async function loadConversations() {
  if (USE_SAMPLE_CHAT) return SAMPLE_CONVERSATIONS;
  return api<Conversation[]>("/conversations");
}

async function loadMessages(organizerId: string) {
  if (USE_SAMPLE_CHAT) return SAMPLE_MESSAGES;
  return api<ChatMessage[]>(`/conversations/${encodeURIComponent(organizerId)}/messages`);
}

function messageTime(value: string) {
  return new Date(value).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false });
}

function ConversationList({ conversations, selectedId, onSelect }: {
  conversations: Conversation[];
  selectedId?: string;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="grid content-start gap-2">
      {conversations.map((conversation) => (
        <button
          key={conversation.organizer_id}
          type="button"
          onClick={() => onSelect(conversation.organizer_id)}
          className={cn(
            "grid min-h-20 gap-1 rounded-lg border p-3 text-left transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50",
            selectedId === conversation.organizer_id && "border-primary bg-selected",
          )}
        >
          <span className="flex items-center gap-2 font-bold">
            {conversation.name}
            {conversation.waiting && <span className="rounded-full bg-wait-soft px-2 py-0.5 text-xs text-wait">Waiting</span>}
          </span>
          <span className="text-xs text-muted-foreground">{conversation.org} · {day(conversation.at)}</span>
          <span className="truncate text-sm">{conversation.last}</span>
        </button>
      ))}
    </div>
  );
}

function ConversationView({ conversation, messages, loading, failed, onRetry, onBack }: {
  conversation?: Conversation;
  messages: ChatMessage[];
  loading: boolean;
  failed: boolean;
  onRetry: () => void;
  onBack: () => void;
}) {
  if (!conversation) {
    return <Empty><MessageSquare className="mx-auto mb-2 size-5" aria-hidden="true" />Choose a conversation to read the messages.</Empty>;
  }

  return (
    <section className="grid min-h-[28rem] grid-rows-[auto_minmax(0,1fr)] overflow-hidden rounded-lg border bg-card">
      <header className="flex items-center gap-3 border-b p-4">
        <Button type="button" variant="ghost" size="icon" className="lg:hidden" onClick={onBack} aria-label="Back to conversations">
          <ArrowLeft aria-hidden="true" />
        </Button>
        <div className="min-w-0">
          <h2 className="truncate font-bold">{conversation.name}</h2>
          <p className="truncate text-xs text-muted-foreground">{conversation.org}</p>
        </div>
      </header>
      <div className="min-h-0 overflow-y-auto p-4">
        {loading && <Loading />}
        {!loading && failed && <Failed onRetry={onRetry}>We can’t load this conversation. Please check your connection and try again.</Failed>}
        {!loading && !failed && messages.length === 0 && <Empty>No messages in this conversation yet.</Empty>}
        {!loading && !failed && messages.length > 0 && (
          <div className="grid content-start gap-3">
            {messages.map((message) => (
              <Message key={message.id} from={message.sender} who={message.who} time={messageTime(message.at)} needsReply={message.needs_reply}>
                {message.body}
              </Message>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export function ChatPage() {
  const [conversations, setConversations] = useState<Conversation[]>();
  const [selectedId, setSelectedId] = useState<string>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [listLoaded, setListLoaded] = useState(false);
  const [listFailed, setListFailed] = useState(false);
  const [messagesLoaded, setMessagesLoaded] = useState(false);
  const [messagesFailed, setMessagesFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [messagesRetryKey, setMessagesRetryKey] = useState(0);
  const selected = useMemo(() => conversations?.find((item) => item.organizer_id === selectedId), [conversations, selectedId]);
  const retry = useCallback(() => setRetryKey((key) => key + 1), []);

  useEffect(() => {
    let active = true;
    const refresh = () => {
      loadConversations()
        .then((next) => {
          if (!active) return;
          setConversations(sortConversations(next));
          setListFailed(false);
          setListLoaded(true);
        })
        .catch(() => {
          if (!active) return;
          setListFailed(true);
          setListLoaded(true);
        });
    };
    refresh();
    const timer = window.setInterval(refresh, POLL_INTERVAL);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [retryKey]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    const refresh = () => {
      loadMessages(selectedId)
        .then((next) => {
          if (!active) return;
          setMessages(next);
          setMessagesFailed(false);
          setMessagesLoaded(true);
        })
        .catch(() => {
          if (!active) return;
          setMessagesFailed(true);
          setMessagesLoaded(true);
        });
    };
    refresh();
    const timer = window.setInterval(refresh, POLL_INTERVAL);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [messagesRetryKey, selectedId]);

  function selectConversation(id: string) {
    setSelectedId(id);
    setMessages([]);
    setMessagesLoaded(false);
    setMessagesFailed(false);
  }

  function backToList() {
    setSelectedId(undefined);
    setMessages([]);
    setMessagesLoaded(false);
    setMessagesFailed(false);
  }

  const showList = !selectedId;
  return (
    <section className="grid gap-4">
      <PageTitle>Chat</PageTitle>
      {!listLoaded && <Loading />}
      {listLoaded && listFailed && <Failed onRetry={retry}>We can’t load the conversations. Please check your connection and try again.</Failed>}
      {listLoaded && !listFailed && conversations?.length === 0 && <Empty>No conversations yet. Organizer messages will appear here.</Empty>}
      {listLoaded && !listFailed && conversations && conversations.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[minmax(16rem,22rem)_minmax(0,1fr)]">
          <section className={cn("grid content-start gap-3", !showList && "hidden lg:grid")}>
            <h2 className="font-bold">Conversations</h2>
            <ConversationList conversations={conversations} selectedId={selectedId} onSelect={selectConversation} />
          </section>
          <div className={cn(showList && "hidden lg:block")}>
            <ConversationView conversation={selected} messages={messages} loading={!messagesLoaded} failed={messagesFailed} onRetry={() => setMessagesRetryKey((key) => key + 1)} onBack={backToList} />
          </div>
        </div>
      )}
    </section>
  );
}
