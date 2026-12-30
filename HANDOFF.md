# Vector Voyager

Vector Voyager is an authenticated semantic word game built with Streamlit.
Player accounts and game results are stored in MongoDB Atlas; game rules and
embedding calculations are separate from the Streamlit interface.

## Run locally

Install dependencies and run the app:

```sh
pip install -r requirements.txt
streamlit run app.py
```

Configure MongoDB locally in `.streamlit/secrets.toml`, which is ignored by
Git:

```toml
[mongo]
uri = "mongodb+srv://..."
database = "language_learning"
```

Never commit connection strings, credentials, or the secrets file.

For AI hints, add a Groq API key to the same local secrets file:

```toml
[groq]
api_key = "your-groq-api-key"
```

Alternatively, set `GROQ_API_KEY` in the environment. The app makes no
automatic network request for hints; a logged-in player must select **Get AI
hint**. Up to three progressive hints are available per game, and each
successfully generated hint reduces the winning score by 10 points.

## Embeddings

The app loads the filtered, 50-dimensional GloVe asset from
`data/glove_6B_50d_common.txt` (about 8,000 common words). It includes every
curated category target and remains local; vectors are not stored in MongoDB.
No embedding download is performed at startup. If rebuilding the asset, place
the pretrained `glove.6B.50d.txt` file under `data/raw/` and run:

```sh
python scripts/prepare_embeddings.py
```

The asset preparation script also accepts the compatible
`glove-wiki-gigaword-50.gz` input. It stops with a clear error if any category
target is missing from the source vocabulary.

## Project layout

- `app.py` — Streamlit authentication, category picker, game dashboard, hints, and results
- `ai_hints.py` — Groq hint prompts, API calls, and response validation
- `auth.py` — registration and password hashing/verification
- `categories.py` — curated category metadata and target vocabulary
- `embeddings.py` — local vector loading, cosine similarity, beacon selection, and thresholds
- `game.py` — game state, guess validation, hints, feedback, and score calculation
- `scores.py` — MongoDB persistence and retrieval for player results
- `tests/` — focused authentication, game rules, and app-gate checks

Similarity values are cosine scores, not probabilities. Cold/warm/hot cutoffs
are calibrated from the loaded embedding distribution.
