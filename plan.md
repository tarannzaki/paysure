# PaySure — Lean, Demo-Proof Implementation Plan (`plan.md`)

> **Project:** PaySure — UPI Payment Screenshot Fraud Detector  
> **Based on:** [research.md](file:///C:/Users/Taran/.gemini/antigravity/scratch/paysure/research.md)  
> **Goal:** Win the Gemini 4 Sprints today with a small, fast, rock-solid phone app that **never fails in front of a judge**.  
> **Stack:** Python · FastAPI · `google-genai` (Gemini 4) · Cloud Firestore · Pillow (ELA) · One-screen mobile web UI · Google Cloud Run  
> **Status:** Updated after strict-judge review — **waiting for `"go"` before writing/running code.**

---

## 1. The 4 Non-Negotiable Demo Cases (Must Pass 100% Every Time)

| # | Action | Expected Verdict | What the Judge Sees in 2 Seconds |
| :-: | :--- | :---: | :--- |
| **1** | Genuine `₹1,600` screenshot + matching bank credit SMS (`612345678901`) | **GREEN** — `Matched` | Green card, checkmark icon, `UTR 612345678901 and ₹1,600 match your bank SMS. Hand over the goods.` |
| **2** | Same payment edited to `₹16,000` + bank credit SMS (`₹1,600`) | **RED** — `Likely fake` | Red card, cross icon, shows **both** amounts clearly: `Screenshot shows ₹16,000, but your bank SMS shows ₹1,600. Don't hand over.` |
| **3** | Genuine `₹1,600` screenshot checked a **second time** | **RED** — `Already used` | Red card, cross icon, `This payment was already used at [time IST]. Don't hand over.` |
| **4** | Genuine-looking screenshot with **no bank SMS** | **AMBER** — `Not credited yet` | Amber card, clock icon, `No matching credit yet. Hold the goods and say: "Let's wait for my bank alert."` |

**Hard Safety Invariant:** PaySure **never** returns GREEN without a verified, unused, matching bank credit SMS (not on a debit SMS, not on an empty SMS, not when the reuse database is unreachable).

---

## 2. Strict-Judge Review & How This Plan Fixes Every Gap

### 2.1 What Would Make a Judge Forget PaySure — and Our Fix
| Judge Criticism | Fix Built Into PaySure |
| :--- | :--- |
| *"Just another OCR wrapper around Gemini."* | **Clear split:** Gemini 4 reads messy layouts across any UPI app into strict JSON; **fixed deterministic server code** makes the verdict (tested for every rule). |
| *"Any fake app makes a clean unedited screenshot."* | Demo Case 3 catches an **unedited genuine screenshot** reused twice via hashed UTR tracking, and Case 4 proves a screenshot alone **never** turns green. |
| *"Too busy / hard to read at a noisy shop counter."* | One phone screen. Verdict card dominates the view in **2 seconds** — solid color + crisp SVG icon + 2-word title + plain sentence + exact words to say to the buyer. **No gradients, no emoji, no buzzwords.** |
| *"Is Gemini actually running live?"* | 100% real server-side Gemini 4 API calls (`GEMINI_MODEL=gemini-4-hydrogen` for demo). No mocked or hardcoded demo answers. Quietly show model name and latency inside `"See why"`. |

### 2.2 Live Demo Failure Playbook (What Could Break & How We Prevent It)
| Failure Risk | Root Cause | Concrete Safeguard |
| :--- | :--- | :--- |
| **Gemini 4 rate limit (`429`) mid-pitch** | Free tier may cap `gemini-4-hydrogen` at ~20 RPD / 5 RPM *(unverified until tested)* | Develop & iterate on `gemini-3.5-flash-lite`; switch to `gemini-4-hydrogen` only for final verification & live pitch. **1 call per check, zero auto-retries**, disable buttons while loading to stop double-taps, pace 4 demo clicks across ~60s. |
| **Cloud Run billing / `gcloud` blocker** | `gcloud` is not installed on this laptop, and Cloud Run requires a billing-linked GCP project even on free tier *(verified in Cloud Run docs)* | **Deploy early (Step 3)** right after core backend works. Ask user upfront whether they have an event GCP account/credits or want to install `gcloud`. Never discover deploy blockers at 4:45 PM. |
| **Cloud Run cold-start / multi-instance wipes reuse memory** | In-memory dict resets between containers, breaking Demo Case 3 (`Already used`) | Use **Firestore (`used_payments`)** on Cloud Run. If testing before Firestore is enabled, pin `--max-instances=1` temporarily. |
| **Forgot to reset before judge arrives** | Demo Case 1 turns RED (`Already used`) instead of GREEN | Put a clear one-tap **"Reset demo"** button at the bottom that deletes **only** `SHA-256("612345678901")` and shows a plain confirmation line (`Demo reset. Ready.`). |
| **Python 3.14 Windows wheel failure (`grpcio` / `firestore`)** | Laptop runs Python 3.14.7 *(unverified wheels)* | Test `pip install` in Step 1. Pin Cloud Run `Dockerfile` to `python:3.12-slim` for guaranteed Linux wheels. If local `google-cloud-firestore` wheel fails on 3.14, use Firestore REST or local Python 3.12. |
| **Stale browser cache breaking live updates** | Service Workers aggressively cache old HTML/JS | **Cut Service Worker / PWA Share Target from today's build.** Serve clean no-cache headers on API and versioned/fresh static assets. |
| **Venue Wi-Fi drops during pitch** | Conference Wi-Fi congestion | Test live Cloud Run URL over **phone mobile data** after every deploy; record a 1-minute live backup video once demo passes. |

### 2.3 Scope Cut: Moved to "Later" (Not Built Today)
These features do **not** help win the 4-case live demo and are deferred so the core app stays small and unbreakable:
- **PWA Service Worker & Android WhatsApp Web Share Target (`manifest.json`, `sw.js`)** — high stale-cache risk, requires Home Screen WebAPK install.
- **EXIF / PNG Software Metadata Scanner** — WhatsApp strips EXIF; not needed for any of the 4 core demo cases.
- **User accounts / login / merchant history dashboard** — zero-friction single screen is faster for a counter demo.
- **Direct bank SMS auto-reader / Soundbox webhook / regional languages** — great V2 answers for judge Q&A, not in V1 code.

---

## 3. Architecture & Rules

```text
Seller's Phone (1 screen, mobile-first HTML/CSS/JS)
        │  POST /api/check (screenshot + optional bank SMS)
        ▼
FastAPI on Cloud Run (0.0.0.0:$PORT, Python 3.12 container)
   ├── 1. Validate image (JPG/PNG/WebP, <= 10 MB, RAM only — never saved)
   ├── 2. [Step 5] Pillow ELA heatmap (JPEG Q=90, diff x 15, skip safely on error)
   ├── 3. Single live Gemini API call (google-genai) -> strict ExtractionResult JSON
   ├── 4. Pure deterministic verdict engine (verdict.py) -> GREEN / AMBER / RED
   └── 5. Firestore `used_payments` (SHA-256(UTR) only, atomic create, fail-closed)
```

### Deterministic Verdict Rules (Strict Order — 1 Unit Test Per Rule)
Normalize amounts to integer paise (`Decimal`) and strip whitespace from UTRs before comparing.

| Order | Rule | Verdict | Plain-English Title & Action |
| :---: | :--- | :---: | :--- |
| **1** | Not a payment screen, OR both amount and UTR missing | **AMBER** | **Can't read this** — Ask for a clearer screenshot. |
| **2** | Status is `pending` or `failed` | **AMBER** | **Payment not completed** — Hold the goods. |
| **3** | Screenshot UTR is present and not strictly 12 digits (`^\d{12}$`) | **RED** | **Likely fake** — A UPI reference has 12 digits. Don't hand over. |
| **4** | Credit SMS has same UTR, different amount | **RED** | **Likely fake** — Shows both amounts (`₹16,000` vs `₹1,600`). Don't hand over. |
| **5** | Valid 12-digit UTR hash already in `used_payments` | **RED** | **Already used** — Shows when it was first used (IST). Don't hand over. |
| **6** | Credit SMS matches both 12-digit UTR and exact amount | **GREEN** *(or AMBER if DB fails)* | **Matched** — Atomically saves `SHA-256(UTR)` only. Hand over the goods. *(Fail-closed: DB unreachable → AMBER `Couldn't check for reuse`, never GREEN.)* |
| **7** | `editing_confidence == "high"` | **RED** | **Likely fake** — Lists the visible editing signs. Don't hand over. |
| **8** | Everything else (no SMS, debit SMS, mismatched UTR) | **AMBER** | **Not credited yet** — Hold the goods and say: *"Let's wait for my bank alert."* |

### Operating Rules (Enforced Throughout Build)
- **Server-only API key:** `GEMINI_API_KEY` stays strictly in server env / Cloud Run secret. Never in frontend code, logs, or git.
- **No mock/hardcoded app results:** Every `/api/check` in the live app makes a real Gemini API call. (Offline `pytest` mocks Gemini only to test HTTP plumbing and pure verdict rules.)
- **Zero raw retention:** Images, heatmaps, SMS text, and plain UTRs are never written to disk or database.
- **Stop-on-2-failures rule:** If any command, test, or deploy fails twice, stop immediately, diagnose root cause, and report to the user.
- **Ask first:** Always ask the user before anything that costs money, needs an API key / credentials, installs external CLIs, or deletes files.
- **Proof after every step:** Never claim a step works without running tests, opening/hitting the running app, executing the demo, and showing real output/evidence.

---

## 4. Small-Step Build & Verification Plan

Each step is small, independently verifiable, and leaves the app working.

### Step 1: Verify Environment, Dependencies & Deterministic Rule Tests
- Ask permission to run `pip install` (network access) into `.venv` and inspect installed `google-genai` version/retry APIs on Python 3.14.
- Keep `app/verdict.py`, `app/storage.py`, `app/schemas.py`, `app/config.py` lean and aligned with this plan (remove unused metadata/PWA bloat if approved).
- Write `tests/test_verdict.py` and `tests/test_storage.py` covering **every single rule (Rules 1–8)** plus debit SMS, spaced UTR, Indian currency formatting, atomic reuse race, scoped demo reset, and Firestore outage fail-closed.
- **Proof shown to user:** Full `pytest` pass output with every rule explicitly tested.

### Step 2: Generate 4 Synthetic Demo Samples + Wire Real Gemini Live Smoke Test
- Run `scripts/generate_samples.py` to create the 4 realistic demo UPI screenshots (`1-genuine-1600.jpg`, `2-edited-16000.jpg`, `3-no-bank-sms-850.jpg`, `4-short-utr-1200.jpg`).
- Ask user to provide/configure `GEMINI_API_KEY` in local `.env` (never pasted in chat if avoidable — user can edit `.env` directly).
- Build minimal 1-screen mobile UI (`static/index.html`, `styles.css`, `app.js`): upload + preview, SMS textarea, big `"Check payment"` button, 2-second Verdict Card, `"Try a sample"` row (4 buttons), `"See why"` collapsed comparison table, `"Reset demo"` link. **Zero gradients, zero emoji, zero buzzwords.**
- **Proof shown to user:** Start local FastAPI server, run **all 4 core demo cases live against real Gemini** (`gemini-3.5-flash-lite` first to conserve Gemini 4 quota), verify exact JSON/verdicts + open and visually inspect the rendered phone screen.

### Step 3: Deploy Early to Public Google Cloud Run URL + Firestore
- Ask user before any GCP action: confirm GCP project ID, billing/event credits status, Firestore database creation, and `gcloud` CLI setup.
- Add production `Dockerfile` (`python:3.12-slim`, `uvicorn` on `0.0.0.0:$PORT`) and deploy to Cloud Run with `GEMINI_API_KEY` configured server-side and Firestore `used_payments` enabled.
- **Proof shown to user:** Live public `https://...run.app` link + live test results of all 4 demo cases (including Green → Red `Already used` → `Reset demo` → Green) against the public Cloud Run service.

### Step 4: Add Pillow ELA Pixel Check (Optional Enhancement After Live Link Works)
- Wire server-side Pillow ELA (`quality=90`, gain `× 15`) into `/api/check` as Image 2 for Gemini and into `"See why"` as `"Pixel check"` (*"Brighter areas may have been edited. This is a hint, not proof."*).
- Add `tests/test_forensics.py` verifying measured ELA brightness ratio on `2-edited-16000.jpg` vs `1-genuine-1600.jpg` and graceful skip on corrupt input.
- Re-deploy to Cloud Run and verify the live link still passes all 4 core demo cases.
- **Proof shown to user:** `pytest` output + actual measured ELA ratio + live verification on the Cloud Run URL.

### Step 5: Switch to Gemini 4 (`gemini-4-hydrogen`) & Final 3-Persona Review
- Switch `GEMINI_MODEL=gemini-4-hydrogen` on Cloud Run (single env var change) and run **1 full 4-case live verification pass** (only 4 API calls!).
- Conduct the **3-Persona Review** on the live app:
  1. **Strict Judge:** Clarity in 2 seconds, real Gemini 4 proof, honesty about limits, zero rough edges.
  2. **Shopkeeper with One Hand Free:** 320px–390px phone ergonomics, ≥48px buttons, readable outdoors, zero sideways scroll, clear spoken script.
  3. **Scammer Trying to Beat It:** Prompt-injection text in SMS/image, debit SMS trick, spaced/short UTR, replayed screenshot, oversized/corrupt upload, double-click race.
- Fix the **3 biggest problems** found, re-run tests, re-deploy, and re-verify the live public Cloud Run link.
- **Proof shown to user:** Final test output, live Gemini 4 demo run proof, and the 3 fixes made.

---

## 5. Current Workspace Note (Transparency)

Before your review message arrived, initial draft backend files (`app/*.py`, `scripts/generate_samples.py`, `requirements.txt`, `.env.example`) were written into `C:\Users\Taran\.gemini\antigravity\scratch\paysure` and an empty `.venv` was created (no packages installed yet). **No further code or commands have been run.** When you say **"go"**, we will trim those files to match this leaner plan and start cleanly at **Step 1**.
