# Frontend design rules

These rules keep every page looking the same, whoever builds it and whichever AI tool they use. Read `../AGENTS.md` first, then this file, before you create or change any page.

**Tools:** Next.js, TypeScript, Tailwind CSS 4, shadcn/ui, Lucide icons, next-themes, zod validation, react-hook form. All are installed. Do not add another UI library, icon using ICONSAX or font.

## Before you write a page
1. Open the page in the prototype. It is the truth for layout and words: https://claude.ai/artifact/LQLLdWGARxuc9hi3GCWt6j
2. Run `npm run dev` and open `/design`. It shows every part with sample data, in light and dark.
3. Look for the part in this order: `components/`, then `components/ui/`, then shadcn (`npx shadcn@latest add <name>`).
4. Make a new part only if none fits. Put it in `components/` and add it to `/design`.
5. If the design is missing something, ask the person. Do not invent a new colour, shadow or button style.

## Where design lives
| Path | What is inside |
|---|---|
| `app/globals.css` | Colours for light and dark, corners, font, text sizes. The only file with colour codes |
| `components/ui/` | shadcn parts, small names like `button.tsx`. Already changed to fit our design |
| `components/` | Our own parts, names like `StatusBadge.tsx` |
| `app/design/` | The page with all parts. It does not open on the live site |
| `lib/status.ts`, `lib/format.ts` | Status names, money, dates, score level |
| `components.json` | Settings for the shadcn command |

After `npx shadcn@latest add`, check the changes before you keep them. Never let it overwrite `button`, `input`, `select` or `globals.css`.

## Four principles
1. **One main action.** One green button on a screen at a time. Everything else is quiet.
2. **Say who acts next.** Every request shows if it waits for staff or for the organizer.
3. **Numbers first.** Amount, score, date and people come before long text.
4. **No surprises.** Show the exact message before it is sent. Never hide a problem.

## Colours, light and dark
Use these classes. Each one changes by itself in dark mode, so you almost never need `dark:`.

| Class | Light | Dark | Use it for |
|---|---|---|---|
| `bg-background` | `#ffffff` | `#18201a` | Main page area |
| `text-foreground` | `#152018` | `#e9efe9` | Main text |
| `bg-sidebar` | `#f4f6f4` | `#101611` | Sidebar, top bar, sign-in page |
| `bg-card` | `#ffffff` | `#18201a` | Cards |
| `bg-muted` | `#eaefea` | `#242e26` | Quiet fills, middle score |
| `text-muted-foreground` | `#526055` | `#a9b6ab` | Labels, dates, help text |
| `bg-accent` | `#eaefea` | `#242e26` | Hover only |
| `border` | `#d5dcd5` | `#364238` | Borders and lines |
| `bg-primary text-primary-foreground` | `#4fae5a` | `#4fae5a` | The one main button, high scores. Text is white and bold |
| `bg-primary-hover` | `#43994d` | `#43994d` | Main button on hover |
| `bg-selected text-selected-foreground` | `#e2f3e4` | `#1b3c22` | Current menu item, chosen package, staff messages |
| `ring-highlight` | `#f5a524` | `#f5b043` | A message that needs a reply, held money. Never text or buttons |
| `text-info` | `#1b5a9e` | `#a3c9f4` | Links, and text on `info-soft` |
| `bg-info-soft` | `#e3edf9` | `#18314d` | Staff act next |
| `text-wait` | `#7a4a00` | `#f4cb80` | Text on `wait-soft` |
| `bg-wait-soft` | `#fcedcc` | `#43310f` | The organizer acts next |
| `text-good` | `#1f6b3a` | `#a5dbb0` | Passed rules, and text on `good-soft` |
| `bg-good-soft` | `#e0f2e4` | `#193a22` | Approved |
| `text-danger` | `#b3261e` | `#f4aca6` | Errors, missed rules, warnings |
| `bg-danger-soft` | `#fbe8e6` | `#4a1e1a` | Declined |
| `bg-destructive` | `#b3261e` | `#b9322a` | The last Decline button, unread number |

- **Never** write a colour code in a page, and never use Tailwind colours like `bg-green-500`, `text-gray-600`, `bg-white` or `text-black`. They break dark mode. The only exception is `text-white` on `bg-destructive`.
- White on this green is a little light, so keep that text short and bold: button names and scores only.
- Colour never works alone. The words must say the same thing.
- Do not use Grab's logo or its exact green. This is not an official Grab product.

### Theme
- The portal follows the device first. `ThemeSwitch` lets the person choose Light, Dark or Same as device, and it is remembered on that device.
- `ThemeSwitch` is already in `AppShell` and on the sign-in page. Do not add another one.
- To show a different icon in each theme, use `dark:hidden` and `hidden dark:block`. Do not read the theme in code while the page loads.

## Text
One font, Plus Jakarta Sans. It is already the default.

| Use | Class |
|---|---|
| Page title and key numbers, 21px | `text-title font-bold` |
| Card and section titles, 14px | `font-bold` |
| Normal text, 14px | nothing, it is the default |
| Labels and dates, 12.5px | `text-xs text-muted-foreground`. Nothing smaller |

Numbers in tables use `tabular-nums` and `text-right`.

## Space and shape
- Space: use `1, 2, 3, 4, 6, 8` from Tailwind (4 to 32px), like `gap-4` or `p-4`.
- Corners: `rounded-md` for buttons and inputs, `rounded-lg` for cards, `rounded-xl` for messages and the ticket.
- Only `DecisionCard`, menus and dialogs have a visible shadow. Other cards have a border.

## Every screen size
Write the phone version first, then add `sm:`, `md:` and `lg:`.

| Screen | Width | What changes |
|---|---|---|
| Phone | under 640px | One column. Top bar with a menu. Lists are cards. Buttons 44px high, inputs 16px text |
| Large phone, small tablet | `sm:` 640px | More side space. Buttons 40px high. Status tabs wrap |
| Tablet | `md:` 768px | Lists become tables. Four facts in one row |
| Laptop | `lg:` 1024px | Sidebar appears. Request page has two columns |
| Big screen | over 1280px | The content stops growing and stays in the centre |

- The page never scrolls sideways. Only `StatusTabs` and wide tables can scroll inside themselves.
- Use `minmax(0,1fr)` or `min-w-0` when a column holds long text.
- Use `min-h-dvh`, not `h-screen`, because phone browsers hide part of the screen.
- Never hide a decision, an amount or a warning on a small screen.
- Nothing may need a mouse hover to be understood.

## Our parts
| Part | Rules |
|---|---|
| `AppShell` | Around every signed-in page: sidebar, top bar, theme. Already in `(staff)/layout.tsx` |
| `PageTitle` | One on each page |
| `Button` (ui) | `default` is the green one. `outline` for the rest. `destructive` only for the last step of declining. Says the result: "Approve $5,000", not "OK". **No text under a button** |
| `StatusBadge`, `LowScoreMark` | Give it the status. It picks the colour and the words |
| `Score` | 75 and up is green, 60 to 74 grey, under 60 only a border. Never red |
| `StatusTabs` | One tab for each status, with the number |
| `RequestList` | Table on a laptop, cards on a phone. Low scores last |
| `RequestTicket`, `RequestColumns` | The card around one request. The left border follows the score. On a phone the decision comes first |
| `NextStep` | One line that says who acts next |
| `Facts` | Always four, in this order: amount, score, date, people |
| `DecisionCard` | Only the buttons this status allows. One form open at a time. There is never a box to edit Approve |
| `OrganizerSaid` | What the organizer wrote or countered, above the buttons |
| `PackageChoice` | A package over the budget stays visible, can't be chosen, and says why |
| `Advice` | Jev’s suggestion with at most 3 reasons. Warnings are red. It hides nothing, and never shows an amount or a percentage. Not sure shows “AI is not sure”. No data shows “No advice right now” |
| `Field` | Label, one input, one error line. Keep what the person typed |
| `Message` | Staff right in green, organizer left in grey. `needsReply` adds the marigold line |
| `Loading`, `Empty`, `Failed` | Every page needs all three. They are in `PageState.tsx` |

### Status colours
| Colour | Meaning | Statuses |
|---|---|---|
| Blue | Staff act next | To review, In discussion, Offer ended |
| Yellow | The organizer acts next | Offer sent, Waiting for info |
| Green | Approved | Approved |
| Red | Declined | Declined |
| Grey | Finished alone | Closed |

## Pages
| Page | What is on it, in order |
|---|---|
| Requests | Title, search and sort, `StatusTabs`, `RequestList` |
| Request | Link back, then `RequestTicket`: name and status, `NextStep`, `Facts`, `RequestColumns` |
| Request, details | Event, PDF button, the four rules, score details with notes (closed), `Advice` |
| Request, decision | `DecisionCard`, organizer, history (closed) |
| Chat | Waiting chats first. Laptop: list and conversation side by side. Phone: the list, then one conversation with a back button |
| Budget, Scoring | Everyone can see them. Only an admin gets controls to change them |
| Admin area | Only for admins: Dashboard, Bot answers, Staff, Settings |

## Words
- Simple English, short sentences. "Sentence case", not "Title Case".
- Dates like 14 Feb (`day()`). Money like $5,000 (`money()`). Support without money is "No money".
- Show who decided, like "by Dara". Never add "Handled by" or "Take over".
- Errors say what is wrong and what to do.

## Easy to use for everyone
- Use real buttons, links, labels and tables. Everything works with the keyboard, and the focus line stays visible.
- Icons are 20px next to a word in the menu. An icon without words needs an `aria-label`.

## Code rules for pages
- Get data only through `lib/api.ts`. Use Supabase only to sign in.
- Never send an amount to Approve. Send `package_id` or nothing.
- No business rules here. Show data and send the choice.
- Join classes with `cn()` from `lib/utils.ts`. No `style={}` and no new CSS files.

## Check before you say it is done
- [ ] It looks like the same page in the prototype
- [ ] No colour codes or Tailwind colours like `green-500` in pages or parts
- [ ] One green button, and no text under buttons
- [ ] Light and dark both look right
- [ ] 320, 390, 768, 1024 and 1440px wide all look right, with no sideways scrolling
- [ ] `Loading`, `Empty` and `Failed` work
- [ ] `npm run lint && npm run build` passes

## When the design changes
Change `app/globals.css` or the part first, then this file, then add a line to `../docs/DECISIONS.md`.

<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

<!-- BEGIN:nextjs-agent-upgrade -->

## Next.js upgrade reminders

Upgrade reminders emitted by this project's installed Next.js CLI during `next dev` or `next build` are part of the `experimental.agentUpgrade` workflow. Follow these reminders' instructions while respecting user instructions declining upgrades.

# Forms & Validation (React Hook Form + Next.js)

## Stack & Libraries
- **Form State:** `react-hook-form`
- **Validation:** `zod` with `@hookform/resolvers/zod`
- **Mutations:** Next.js Server Actions (`"use server"`)

## Conventions
- **Client Boundary:** Always mark form components with `"use client"` at the top of the file. Keep page wrappers as Server Components.
- **Shared Schemas:** Define Zod schemas in a shared file (e.g., `lib/schemas/*.ts`) and infer TypeScript types using `z.infer<typeof schema>`. Reuse the exact same schema on both client and server.
- **Resolver Setup:** Initialize `useForm` with `resolver: zodResolver(schema)` and explicit `defaultValues` for every field to prevent uncontrolled-to-controlled warnings.
- **Server Action Integration:**
  - Call Server Actions inside `handleSubmit(onSubmit)` or via the `<Form control={control} action={serverAction}>` component.
  - Use `formState.isSubmitting` to disable submit buttons and show loading states.
  - Map server-side validation failures back to fields using `setError("fieldName", { message })` and general errors to `setError("root.server", { message })`.

## Don'ts
- **Never trust client validation alone:** Always re-validate incoming payloads with `schema.safeParse(data)` inside the Server Action before mutating data.
- **Do not use `useState` for form inputs:** Let `register` or `<Controller>` manage input state.
- **Do not import server-only modules** (database clients, secrets) into files containing `useForm`.
- **Do not swallow Server Action errors:** Always return structured `{ ok: boolean, fieldErrors?, formError? }` responses from actions rather than throwing unhandled exceptions for expected validation errors.
<!-- END:nextjs-agent-upgrade -->
