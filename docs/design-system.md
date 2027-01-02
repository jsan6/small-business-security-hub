# Design system

How Security Hub looks, and the rules that keep every page the same. It should feel calm: one thing to do, room around it, and color only when it says something.

The values are in [`index.css`](../frontend/src/index.css). Tests check them ([`colors.test.ts`](../frontend/tests/colors.test.ts), and every page in light and dark in [`accessibility.test.ts`](../frontend/tests/pages/accessibility.test.ts)).

## Five rules

1. **One main button on a screen.** It's the next thing most people should do. In a list, a row's own button is quiet.
2. **Color has a meaning.** Green is done, amber is "look at this", red is "fix this" or "can't be undone". Everything else is ink on a card. A word always says the same as the color.
3. **The same thing looks the same everywhere.** Use the building blocks below, not a new mix of classes.
4. **Less on the page.** Fold what isn't needed yet, and don't say the same number twice.
5. **Nothing moves without a reason,** and nothing moves at all with "reduce motion".

## Light and dark

It follows the computer or phone. There is no switch: the system already has one. Printed pages are always light.

A picture that's always dark (Security Wrapped) has the class `stay-dark` around it.

## Colors

Named by what they're for. Tailwind's own palette is switched off, so `text-slate-400` does nothing.

| Name | Use it for |
|---|---|
| `page`, `card`, `sunken` | The page, a card on it, and a field or box inside a card |
| `raised`, `raised-strong` | Pointed at, chosen, or a small label |
| `line`, `line-strong` | Around a card and between rows, and around something you can press or type in |
| `ink`, `body`, `quiet` | Headings and names, sentences, and small notes |
| `accent`, `on-accent`, `accent-hover`, `accent-soft`, `accent-line` | The main button, and where you are |
| `link` | Words you can press |
| `good`, `warn`, `bad` | Words with a meaning. Each has `-soft` (behind it), `-line` (around it) and `-fill` (a solid mark) |
| `paper-…` | Sheets to print. White in the dark too |
| `risk-…`, `chart` | Charts only |

Words are at least 4.5 to 1 against what's behind them, and lines around fields 2.5 to 1 or better.

## Type

One family, Inter or the system's own.

| What | Classes |
|---|---|
| The page's name (one `h1`) | `text-3xl font-semibold tracking-tight text-ink` |
| A section (`h2`) | `text-lg font-semibold text-ink` |
| A card or row (`h3`) | `font-semibold text-ink` |
| Sentences | `text-sm leading-6 text-body`, at most about 75 letters wide (`max-w-2xl`) |
| Notes | `text-xs` or `text-sm` in `text-quiet`. Nothing under 12 pixels |

Sentence case everywhere: "Add a device", not "Add A Device".

## Space

Steps of 4 pixels. Between sections `space-y-6`, inside a card `p-5 sm:p-6`, between a heading and its text `mt-1` or `mt-2`, between buttons `gap-3`.

## Building blocks

| Block | How | Notes |
|---|---|---|
| The top of a page | `<PageHeader>` | Its name, one or two sentences, and at most one main button |
| A few numbers | `<Stats>` | One strip. Red only with `alert`, and never for a zero |
| Main button | `btn btn-main` | One on a screen |
| Quiet button | `btn btn-quiet` | Everything else you press |
| Small button | add `btn-small` | In a row or card. On a phone it's still 44 pixels tall |
| Can't be undone | `btn btn-bad` | Only on the last step, never on the first |
| Link | `text-link hover:underline` | Underlined inside a sentence |
| Card | `card p-5 sm:p-6` | No card inside a card: use `rounded-lg border border-line` |
| Field | `field` | With a label above it, always |
| Nothing here yet | `<EmptyState>` | Says what will be here, and has the first step |
| Loading | `<LoadingState>` | Says what's loading |
| Couldn't load | `<LoadError>` | Says what to do, with "Try again" |
| A form over the page | `<Modal>` | Holds the keyboard, closes with Escape |

## Tables

Only for things people compare. Headings are `text-xs text-quiet`. In a narrow space every row becomes a card (`@max-2xl:stacked-table`).

## Icons

Lucide, 16 to 20 pixels, always next to words. An icon alone needs an `aria-label`, and is only used where space is short.

## Phones

Everything works at 320 pixels wide without scrolling sideways. What you press is at least 44 by 44 pixels.
