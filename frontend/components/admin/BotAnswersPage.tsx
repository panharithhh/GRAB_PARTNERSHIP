"use client";

import { useEffect, useState } from "react";
import { AdminOnly } from "@/components/AdminOnly";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PageTitle } from "@/components/PageTitle";
import { Field } from "@/components/Field";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { notify } from "@/lib/notifications";

const USE_SAMPLE_DATA = true;

type BotAnswer = { id: number; question: string; answer: string; other_words: string; show_as_button: boolean; position: number; updated_at?: string };
type BotQuestion = { id: number; question: string; result: "unknown" | "partly"; created_at: string };
type AnswerDraft = Omit<BotAnswer, "id" | "updated_at">;

const SAMPLE_ANSWERS: BotAnswer[] = [
  { id: 1, question: "What does Grab sponsor?", answer: "We support university, community and public events with promo codes, pickup points or sponsorship.", other_words: "", show_as_button: true, position: 1 },
  { id: 2, question: "What are the requirements?", answer: "One PDF with the date, venue, number of people and the support you need.", other_words: "", show_as_button: true, position: 2 },
  { id: 3, question: "How long does review take?", answer: "We review proposals in order and reply here when ready.", other_words: "", show_as_button: true, position: 3 },
];
const SAMPLE_QUESTIONS: BotQuestion[] = [{ id: 1, question: "Can Grab sponsor a private event?", result: "unknown", created_at: "2027-02-14T10:00:00+07:00" }];
const EMPTY_DRAFT: AnswerDraft = { question: "", answer: "", other_words: "", show_as_button: false, position: 100 };

function answerDraft(answer: BotAnswer): AnswerDraft {
  return {
    question: answer.question,
    answer: answer.answer,
    other_words: answer.other_words,
    show_as_button: answer.show_as_button,
    position: answer.position,
  };
}

export function BotAnswersPage() {
  const [answers, setAnswers] = useState<BotAnswer[]>();
  const [questions, setQuestions] = useState<BotQuestion[]>();
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [editingId, setEditingId] = useState<number>();
  const [draft, setDraft] = useState<AnswerDraft>(EMPTY_DRAFT);
  const [adding, setAdding] = useState(false);
  const [saving, setSaving] = useState(false);
  const [removingId, setRemovingId] = useState<number>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    let active = true;
    const load = USE_SAMPLE_DATA
      ? Promise.resolve({ answers: SAMPLE_ANSWERS, questions: SAMPLE_QUESTIONS })
      : Promise.all([
        api<{ items: BotAnswer[] }>("/admin/bot-answers"),
        api<{ items: BotQuestion[] }>("/admin/bot-questions"),
      ]).then(([answerResult, questionResult]) => ({ answers: answerResult.items, questions: questionResult.items }));
    load.then((next) => {
      if (!active) return;
      setAnswers(next.answers);
      setQuestions(next.questions);
      setFailed(false);
      setLoading(false);
    }).catch(() => {
      if (!active) return;
      setFailed(true);
      setLoading(false);
    });
    return () => { active = false; };
  }, [retryKey]);

  function startAdd() {
    setAdding(true);
    setEditingId(undefined);
    setDraft(EMPTY_DRAFT);
    setError(undefined);
  }

  function startEdit(answer: BotAnswer) {
    setAdding(false);
    setEditingId(answer.id);
    setDraft(answerDraft(answer));
    setError(undefined);
  }

  function closeForm() {
    setAdding(false);
    setEditingId(undefined);
    setDraft(EMPTY_DRAFT);
    setError(undefined);
  }

  async function saveAnswer() {
    if (saving || !draft.question.trim() || !draft.answer.trim()) return;
    setSaving(true);
    setError(undefined);
    const loadingId = notify.loading(editingId ? "Saving answer…" : "Adding answer…");
    try {
      let createdId = editingId;
      if (USE_SAMPLE_DATA) {
        createdId = editingId ?? Math.max(...(answers ?? []).map((answer) => answer.id), 0) + 1;
      } else if (editingId) {
        await api(`/admin/bot-answers/${editingId}`, "PUT", draft);
      } else {
        const result = await api<{ id: number }>("/admin/bot-answers", "POST", draft);
        createdId = result.id;
      }
      setAnswers((current) => {
        const next = current ?? [];
        const saved = { ...draft, id: createdId ?? 0 };
        return editingId ? next.map((answer) => answer.id === editingId ? saved : answer) : [...next, saved];
      });
      notify.dismiss(loadingId);
      notify.success(editingId ? "Answer saved." : "Answer added.");
      closeForm();
    } catch (reason) {
      notify.dismiss(loadingId);
      const message = reason instanceof ApiError && reason.code === "already_exists" ? "That question already has an answer." : "We couldn’t save the answer. Please try again.";
      setError(message);
      notify.error(message);
    } finally {
      setSaving(false);
    }
  }

  async function removeAnswer(id: number) {
    if (saving) return;
    setSaving(true);
    const loadingId = notify.loading("Removing answer…");
    try {
      if (!USE_SAMPLE_DATA) await api(`/admin/bot-answers/${id}`, "DELETE");
      setAnswers((current) => current?.filter((answer) => answer.id !== id));
      setRemovingId(undefined);
      notify.dismiss(loadingId);
      notify.success("Answer removed.");
    } catch {
      notify.dismiss(loadingId);
      notify.error("We couldn’t remove the answer. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <AdminOnly><Loading /></AdminOnly>;
  if (failed) return <AdminOnly><Failed onRetry={() => { setLoading(true); setRetryKey((key) => key + 1); }}>We can’t load bot answers. Please check your connection and try again.</Failed></AdminOnly>;

  return <AdminOnly>
    <section className="grid gap-6">
      <PageTitle actions={<Button type="button" onClick={startAdd}>Add answer</Button>}>Bot answers</PageTitle>
      {answers?.length === 0 && !adding && <Empty>No bot answers yet.</Empty>}
      <div className="grid gap-3">
        {answers?.map((answer) => (
          <article key={answer.id} className="grid gap-3 rounded-lg border bg-card p-4">
            <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><h2 className="font-bold">{answer.question}</h2><p className="mt-1">{answer.answer}</p></div><span className="text-xs text-muted-foreground">Position {answer.position}</span></div>
            <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" onClick={() => startEdit(answer)}>Edit answer</Button>{removingId === answer.id ? <><Button type="button" variant="destructive" disabled={saving} onClick={() => void removeAnswer(answer.id)}>Remove answer</Button><Button type="button" variant="ghost" onClick={() => setRemovingId(undefined)}>Cancel</Button></> : <Button type="button" variant="ghost" onClick={() => setRemovingId(answer.id)}>Remove</Button>}</div>
          </article>
        ))}
      </div>
      {(adding || editingId !== undefined) && (
        <section className="grid gap-3 rounded-lg border bg-card p-4">
          <h2 className="font-bold">{editingId ? "Edit answer" : "Add answer"}</h2>
          <Field label="Question" value={draft.question} onChange={(event) => setDraft({ ...draft, question: event.target.value })} />
          <label className="grid gap-1.5 text-xs text-muted-foreground" htmlFor="answer-text">Answer</label>
          <textarea id="answer-text" className="min-h-24 rounded-md border border-input bg-transparent px-3 py-2 text-base outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50" value={draft.answer} onChange={(event) => setDraft({ ...draft, answer: event.target.value })} />
          <Field label="Other words, separated by commas" value={draft.other_words} onChange={(event) => setDraft({ ...draft, other_words: event.target.value })} />
          <Field label="Position" type="number" min="0" value={draft.position} onChange={(event) => setDraft({ ...draft, position: Number(event.target.value) })} />
          <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={draft.show_as_button} onChange={(event) => setDraft({ ...draft, show_as_button: event.target.checked })} /> Show as a button in the bot</label>
          {(!draft.question.trim() || !draft.answer.trim()) && <p className="text-sm font-semibold text-danger">Question and answer are required.</p>}
          {error && <p role="alert" className="text-sm font-semibold text-danger">{error}</p>}
          <div className="flex flex-wrap gap-2"><Button type="button" disabled={saving || !draft.question.trim() || !draft.answer.trim()} onClick={() => void saveAnswer()}>{saving ? "Saving…" : "Save answer"}</Button><Button type="button" variant="outline" onClick={closeForm}>Cancel</Button></div>
        </section>
      )}
      <section className="grid gap-3 rounded-lg border bg-card p-4">
        <div><h2 className="font-bold">Questions without an answer</h2><p className="text-sm text-muted-foreground">These questions were not fully matched by the bot.</p></div>
        {!questions?.length && <p className="text-sm text-muted-foreground">No open questions.</p>}
        {questions?.map((question) => <div key={question.id} className="grid gap-1 border-t pt-3"><p>{question.question}</p><span className="text-xs text-muted-foreground">{question.result}</span></div>)}
      </section>
    </section>
  </AdminOnly>;
}
