# PaySure

Check whether a buyer's UPI payment screenshot matches your own bank SMS before handing over the goods.

- **Gemini reads** the payment screenshot and optional bank SMS into strict JSON (1 call per check, no auto-retries).
- **Fixed Python rules decide** the GREEN / AMBER / RED verdict — a screenshot alone can never turn GREEN.
- **Privacy by design:** No screenshots, SMS text, or plain UTRs are saved. Only `SHA-256(UTR)`, amount, and timestamp are stored in `used_payments` to catch reused screenshots.

## Local Run

1. Copy `.env.example` to `.env` and set `GEMINI_API_KEY`.
2. Start the server:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8080
   ```
3. Open `http://127.0.0.1:8080`.
4. Run unit tests:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```

## Deploy to Google Cloud Run (with Firestore)

1. Authenticate and set your GCP project:
   ```bash
   gcloud auth login
   gcloud config set project YOUR_PROJECT_ID
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com firestore.googleapis.com --quiet
   ```
2. Create a Native-mode Firestore database (if not already created):
   ```bash
   gcloud firestore databases create --location=asia-south1 --type=firestore-native
   ```
3. Grant Cloud Run's runtime service account Firestore access (`roles/datastore.user`):
   ```bash
   PROJECT_NUMBER=$(gcloud projects describe YOUR_PROJECT_ID --format='value(projectNumber)')
   gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
     --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
     --role="roles/datastore.user"
   ```
4. Deploy from source (switch `GEMINI_MODEL=gemini-4-hydrogen` for final demo/submission):
   ```bash
   gcloud run deploy paysure \
     --source . \
     --region asia-south1 \
     --no-invoker-iam-check \
     --set-env-vars "GEMINI_MODEL=gemini-3.5-flash-lite,STORAGE_MODE=firestore,ENABLE_ELA=true" \
     --set-env-vars "GEMINI_API_KEY=YOUR_API_KEY"
   ```
   *(For production secret hygiene, prefer Secret Manager via `--set-secrets GEMINI_API_KEY=gemini-api-key:latest`.)*
