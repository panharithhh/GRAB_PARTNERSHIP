/** Same codes as the database. `next` says who acts next. */
export const STATUS = {
  submitted: { label: "To review", next: "staff" },
  info: { label: "Waiting for info", next: "organizer" },
  offered: { label: "Offer sent", next: "organizer" },
  in_discussion: { label: "In discussion", next: "staff" },
  expired: { label: "Offer ended", next: "staff" },
  approved: { label: "Approved", next: "done" },
  declined: { label: "Declined", next: "done" },
  closed: { label: "Closed", next: "done" },
} as const;

export type Status = keyof typeof STATUS;
