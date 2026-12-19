# Andaaz Se — Frontend UI/UX Research & Design Direction

## 1. Problem Statement & Concrete UI Requirements
*Note: The prompt's problem-statement slot was left as a placeholder; this analysis is grounded in the project mission.*

**Mission:** Turn a grandmother's (Dadi's) Hinglish cooking video (e.g., *gajar ka halwa*) into a beginner-friendly, structured recipe that **preserves her vague quantities** ("thoda sa", "andaza se", "swad anusar") with explicit uncertainty flags rather than hallucinating fake gram/ml numbers.

**Target Users & Hackathon Judges:**
- **Primary users:** Beginners cooking from family videos who need clear step-by-step instructions, sensory cues ("jab tak gajar gehre laal na ho jaye"), and honest warnings where Dadi eyeballed a measurement.
- **Judges (3-minute 1080p screen recording):** Care about problem clarity, honest AI uncertainty UX, visible pipeline/provider attribution (Strands + Gemini/AWS vs local), zero broken states, and readable typography for Hinglish + Devanagari.

**Concrete UI Requirements:**
1. **Honest Uncertainty First:** Vague quantities keep Dadi's original wording with a high-contrast amber **"Dadi's estimate"** badge (icon + label, never color alone) and an interactive popover/drawer showing `term`, `interpretation` (if any), `evidence`, and `confidence`.
2. **Traceable Original Speech & Sensory Cues:** Every step supports viewing cleaned instructions alongside a toggleable/collapsible **Dadi's original spoken words** (Hinglish/Devanagari) and highlighted sensory cues.
3. **Transparent Pipeline Progress:** Long-running video processing (`~1–2 min`) shows a live, `aria-live` stage stepper (`Transcribing → Analysing frames → Writing recipe`), elapsed timer, skeleton preview, and clear failure/retry states.
4. **Provider & Job Traceability:** A visible `ProvidersBanner` (`stt`, `vision`, `llm`, `storage`, `agent`, plus `fallback_used` warning) and `job_id` footer matching backend logs for the demo video.
5. **Kitchen-Ready Cook Mode:** Full-screen, one-step-at-a-time view with extra-large text, >= 48px touch targets, arrow-key/swipe navigation, and Screen Wake Lock API support.
6. **1080p Demo & Mobile Polish:** Responsive `360px–1920px`, high-contrast light/dark themes, bilingual Latin + Devanagari legibility, and zero layout shift.

---

## 2. UI/UX Best Practices (Cited)
- **Long-Running Tasks & Progress:** Combine a deterministic stage stepper with `role="progressbar"` and `aria-live="polite"` status announcements so screen readers hear stage transitions without polling spam ([MDN ARIA live regions](https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Guides/Live_regions)). Pair with skeleton placeholders and an explicit cancel/start-over action.
- **AI Uncertainty & Confidence UX:** Avoid raw probability percentages; use calibrated, human-readable badges (e.g., *Dadi's estimate* with low/medium/high confidence) and progressive disclosure ("Why?" popover/drawer) so cooks aren't overwhelmed mid-step ([AI UX Playground](https://www.aiuxplayground.com/), [Wild.codes](https://wild.codes/)).
- **Cooking Mode & Wake Lock:** Active cooking requires large counter-readable typography, generous hit targets, and `navigator.wakeLock.request("screen")` with a visible active indicator and graceful fallback when unsupported ([MDN Screen Wake Lock API](https://developer.mozilla.org/en-US/docs/Web/API/Screen_Wake_Lock_API)).
- **WCAG 2.2 AA Accessibility:** Maintain `>= 4.5:1` body contrast (`>= 3:1` large text/UI), visible `:focus-visible` rings, full keyboard navigation, and honor `@media (prefers-reduced-motion: reduce)` by disabling/shortening non-essential transitions ([W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/), [MDN prefers-reduced-motion](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion)).
- **Bilingual Devanagari + Latin Typography:** **Mukta** (by Ek Type) is a low-contrast, monolinear humanist sans-serif engineered specifically for visual equity between Devanagari and Latin scripts, keeping *matras* (vowel signs) crisp alongside English text ([Google Fonts: Mukta](https://fonts.google.com/specimen/Mukta)). Pairing **Plus Jakarta Sans** or **Inter** for English UI headings with **Mukta** (and **Noto Sans Devanagari** fallback) yields warm, clean Hinglish readability; **JetBrains Mono** handles `job_id` and timestamps.

---

## 3. Component Sources & Bundle Budget
| Source | URL | License | Dependencies / Bundle Impact | Intended Use |
| :--- | :--- | :--- | :--- | :--- |
| **shadcn/ui** | https://ui.shadcn.com | MIT | Tailwind v4 + Radix primitives (`clsx`, `tailwind-merge`, `lucide-react`); tree-shaken (~15–25 KB gzip) | `Button`, `Card`, `Badge`, `Tabs`, `Dialog`/`Sheet`, `Popover`, `Skeleton`, `Toast` in `src/components/ui/` |
| **React Bits** | https://reactbits.dev | MIT + Commons Clause (free for apps; no reselling as UI kit) | Per-component copy via `npx shadcn@latest add @react-bits/...`; avoid heavy `ogl`/`three` WebGL if CSS/SVG suffices, or lazy-load `BlurText` / subtle background (`gsap` ~23 KB gzip if used) | Subtle lazy-loaded landing background + hero title reveal (disabled under `prefers-reduced-motion`) |
| **Magic UI** | https://magicui.design | MIT (core components) | `motion` (Framer Motion, ~30 KB gzip) or pure CSS/Tailwind | Optional `BorderBeam` / `AnimatedList` only if bundle stays lean; prefer CSS transitions `<300ms` for core cards |

*Budget rule:* Keep at most 1 lazy-loaded subtle background effect on the landing screen (paused on `document.hidden`, disabled on `prefers-reduced-motion`), and keep initial JS bundle lean.

---

## 4. Reference Apps & Design Patterns
1. **NYT Cooking** ([Fast Company UX analysis](https://www.fastcompany.com/), [NYT Co](https://www.nytco.com/)): Editorial warmth, clear ingredient-to-step separation, and high-contrast counter-readable Cook Mode with adjustable focus and Wake Lock.
2. **Mela Recipe Manager**: Clean distraction-free card hierarchy, inline sensory/timing highlights, and calm kitchen-friendly spacing without ad clutter.
3. **AI UX Confidence Patterns** ([UX Planet](https://uxplanet.org/)): Inline uncertainty chips with click-to-inspect evidence drawers rather than silent AI guesses or wall-of-text disclaimers.

---

## 5. Design Direction
- **Palette (Warm Kitchen, High Contrast, Light + Dark):**
  - *Light:* Warm cream canvas (`#FAF7F2`), crisp card surface (`#FFFFFF`), deep espresso ink (`#1C1917`), terracotta/gajar-halwa primary accent (`#C2410C`), saffron/turmeric uncertainty badge (`#FEF3C7` bg / `#92400E` text / `#D97706` border), cardamom sage for verified/done (`#15803D`).
  - *Dark:* Warm charcoal (`#141210`), elevated stone (`#1F1C18`), warm ivory ink (`#F5F5F4`), bright terracotta (`#FB923C`), deep amber uncertainty (`#451A03` bg / `#FDE68A` text / `#F59E0B` border).
- **Type Scale & Fonts:** Load `Plus Jakarta Sans` + `Mukta` (Latin + Devanagari subsets) + `JetBrains Mono` via Google Fonts with `display=swap` to prevent layout shift. Hero `clamp(1.85rem, 3vw, 2.75rem)`, section headings `1.25rem`, recipe body `1.0625rem` (`17px`), Cook Mode step `clamp(1.5rem, 2.8vw, 2.25rem)`.
- **Spacing & Motion:** `8px` grid, generous `20–24px` card padding, `12px–16px` radii, `<250ms` `cubic-bezier(0.2, 0.8, 0.2, 1)` micro-interactions, fully suppressed under `prefers-reduced-motion`.
- **Key Screens:** (1) Landing / Upload + Recent Recipes + Providers Banner, (2) Live Processing Stepper + Skeletons + Error Recovery, (3) Hero Recipe View (Summary + Filter + Ingredients + Step Cards + Uncertainty Popover + Cook Mode).
