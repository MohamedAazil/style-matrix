# Style Matrix

**An AI wardrobe assistant.** Photograph your clothes, and Style Matrix sorts them into categories, tracks what is in the wash, and suggests outfits from a plain-text prompt such as *"casual weekend"*.

On top of that it sends a morning outfit, plans clothes for calendar events and trips, answers questions in a chat, imports clothes from order emails, shows outfits on a photo of you, and finds what to buy, sell or ask friends about. Integrations that need outside accounts run as demos until a real provider is configured.

![Style Matrix suggesting outfits for a job interview](docs/images/outfit-ideas.png)

## Contents

- [Features](#features)
- [A day with Style Matrix](#a-day-with-style-matrix)
- [Beyond the closet](#beyond-the-closet)
- [Architecture](#architecture)
- [How it works](#how-it-works)
- [AI models](#ai-models)
- [Database](#database)
- [API reference](#api-reference)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Testing](#testing)
- [Deployment](#deployment)
- [Training the models](#training-the-models)
- [Known limitations](#known-limitations)
- [Photo credits](#photo-credits)
- [Contributors](#contributors)

## Features

| Feature | What it does |
|---|---|
| **Digital wardrobe** | Upload photos in batches, by click or drag and drop, with a preview and progress for each one. Filter by type, and edit or delete items. |
| **Background removal** | Removes the background from each photo on upload. It can be switched off, and the original photo is used if it fails. |
| **Automatic categories** | A ResNet50 classifier sorts clothes into 50 categories, and FashionCLIP picks out shoes and accessories. Any wrong category can be corrected. |
| **Outfit suggestions** | Describe an occasion or style, and get ranked outfits made from your own clothes. |
| **Complete outfits** | Adds shoes and an accessory when you own them, and an outer layer when the prompt or weather calls for one. |
| **Style compatibility** | A trained model scores how well a top and a bottom go together. |
| **Weather-aware suggestions** | Uses your current weather from [Open-Meteo](https://open-meteo.com), only after you ask it to. |
| **Personalised results** | Likes and dislikes change later rankings, and your style profile can influence results. It can be switched off. |
| **Laundry tracking** | "Wear today" moves items to *In the Wash* and leaves them out of suggestions for 5 days. You can undo it or mark items as washed sooner. |
| **Outfit calendar** | See what you wore on each day, and keep outfits you like as saved outfits. |
| **Wardrobe insights** | See your most and least worn clothes, what you never wear, and cost per wear. |
| **Today page** | The home page shows today's outfit for your weather, upcoming events and quick actions. |
| **Morning outfit** | A notification with the day's outfit at a time you choose, in your time zone. |
| **Calendar sync** | Connect Google or Outlook, and each event gets an occasion, a dress code and a planned outfit. |
| **Trip packing** | A capsule of clean clothes for the forecast at your destination, with a packing checklist and a share link. |
| **Chat stylist** | Ask about your wardrobe in plain language. Answers cite your own items. |
| **Order import** | Paste an order email, upload a screenshot or forward an email, then review the items before adding them. |
| **Virtual try-on** | Renders an outfit on a photo of you through a hosted model, or shows a flat-lay preview when none is set up. |
| **Selfie wear logging** | A mirror selfie is matched against your wardrobe, and you confirm the items to log the wear. |
| **Shop the gaps** | Products ranked by how many new outfits they would unlock with what you own, with affiliate links. |
| **Resale** | Finds clothes you don't wear, suggests a price and writes listings for eBay, Vinted or Depop. |
| **Pro plan** | Free and Pro plans with usage limits, demo checkout, and style profiles such as "Work" and "Weekend". |
| **Ask friends** | Share a poll between outfits. Friends vote without an account. |
| **Lookbook and style twins** | An opt-in public page of saved outfits, and people with a similar style. |
| **Stylist marketplace** | Pay a human stylist to review chosen items and suggest outfits. Stylists answer from a stylist desk. |
| **Taste model** | Learns from likes, saves and wears, and reranks suggestions. It can be switched off. |
| **Sustainability** | Cost per wear, how much of the wardrobe gets worn, and estimated savings from rewearing, with a share card. |
| **B2B API** | Categorise, remove backgrounds and score compatibility through an API key, with metering and rate limits. |
| **Themes and shortcuts** | Light and dark themes, a command palette on Ctrl+K or Cmd+K, and grouped navigation. |
| **Onboarding** | New accounts get a short checklist on the Today page. |
| **Works on phones** | The sidebar becomes a bottom navigation bar on small screens, and the app can be installed as a PWA. |
| **Accounts and profiles** | Email login and profile settings through Supabase. |

## A day with Style Matrix

Maya has a job interview this morning and a closet full of clothes she barely remembers buying. Maya is a made-up example, but every result below is what the app really produced for these photos.

### 1. She adds her clothes

Maya photographs 12 items and drops the photos in. Each one gets its background removed, is sorted into a category, and is added to her wardrobe, with progress shown for each photo.

![Photos being uploaded, with progress for each one](docs/images/upload.png)

### 2. Her closet is ready to browse

Her clothes appear on clean, matching backgrounds. Tabs separate what's clean from what's in the wash, and the buttons filter by type.

![Wardrobe page with clothes on clean backgrounds](docs/images/wardrobe.png)

### 3. She fixes what the AI got wrong

The app labelled 8 of the 12 photos correctly on its first try. It called her blue jeans a skirt and her blue shirt a tee, for example. Fixing a label takes a few seconds, and it changes which outfits she gets. She can also add a price here, which is used to work out cost per wear.

![Correcting an item's category to Jeans](docs/images/edit-item.png)

### 4. She asks what to wear

Maya types *"Formal outfit for a job interview"* and shares her weather, which is 28°C and cloudy. The best match is her blue shirt, black trousers and blazer. The blazer is there because the prompt calls for a layer. The sneakers are the only shoes she has added, so a suggestion can only be as good as the closet behind it.

![Ranked outfit suggestions for a job interview](docs/images/outfit-ideas.png)

### 5. She logs what she wears

One tap on **Wear today** records the outfit, and **Undo** is there if she tapped it by mistake.

![Message confirming the outfit was logged, with an Undo button](docs/images/wear-today.png)

Those clothes move to *In the Wash* and stay out of suggestions for 5 days. If she washes something sooner, she can mark it as washed.

![In the Wash tab with a Mark as washed button on each item](docs/images/in-the-wash.png)

### 6. She looks back

The calendar shows what she wore on each day, and her favourite combinations are one tap away as saved outfits.

![Outfit calendar and saved outfits](docs/images/calendar.png)

Insights show how she really uses her wardrobe. Her sneakers and white tee do most of the work, and one dress has never been worn.

![Wardrobe insights](docs/images/insights.png)

### Also in the app

Maya can set a style profile that gently influences her suggestions, and switch it off at any time.

![Profile settings](docs/images/settings.png)

The whole app works on a phone, with a bottom navigation bar in place of the sidebar. Signing in looks like this:

<p>
  <img src="docs/images/phone-wardrobe.png" alt="Wardrobe page on a phone" width="260">
  <img src="docs/images/login.png" alt="Sign in page" width="520">
</p>

### How these screenshots were made

The screenshots come from the app running locally, with the real AI models and a live forecast from Open-Meteo. Login and photo storage used a local stand-in for Supabase. The clothes are openly licensed [stock photos](#photo-credits), not one person's wardrobe. The wear history and prices are sample data added for the example, so the calendar and insights have something to show.

## Beyond the closet

The features below build on the wardrobe, the models and the wear history. Each one can be switched off with a `FEATURE_<NAME>=false` variable, and the app hides it. Features that depend on an outside service show a *Demo mode* badge until a real provider is configured. See [Configuration](#configuration).

### Daily habit

The **Today** page is the home page. It shows an outfit picked for the current weather from clean clothes, today's events, quick actions and, for new accounts, a three-step setup checklist. One tap logs the outfit as worn.

The **morning outfit** sends that outfit as a notification at a set local time, such as 07:30 in `Europe/London`. A scheduler calls a cron endpoint, and each user gets at most one notification a day, within 3 hours of their time. Notifications also land in an in-app **Inbox**, alongside poll results, stylist replies and imported orders. The app is an installable PWA with a service worker that shows push notifications.

**Calendar sync** connects Google or Outlook and reads the next 14 days. Each event is given an occasion and a dress code, by the language model when one is configured or by keyword rules otherwise, and gets a planned outfit that can be swapped, replaced or accepted. Events can also be added by hand.

**Trip packing** takes a destination, dates and activities, gets the forecast from Open-Meteo, and picks a small capsule of clean clothes that combine into the most outfits. It produces day-by-day outfits and a packing checklist, and the trip can be shared through a read-only link.

### AI stylist

The **chat stylist** answers questions such as *"what goes with my navy blazer?"*. It uses tools to search the wardrobe, suggest outfits, check the weather, read wear statistics and log a wear, and it cites items so they appear as thumbnails in the reply. Replies stream as they are written.

**Order import** reads an order-confirmation email or a screenshot and lists the clothes it found, with name, category, colour, brand and price. You edit or remove items before they are added. Each account also gets a private forwarding address for order emails. Pasted emails work without a language model through built-in rules; screenshots need a live model.

**Virtual try-on** renders the chosen items on one of your body photos through a hosted predictions API, one garment at a time. When no try-on service is configured, it shows a flat-lay board of the outfit instead.

**Selfie wear logging** takes a mirror selfie, splits it into body regions, and finds the closest wardrobe items for each with FashionCLIP. You confirm the matches, and the wear is logged the same way as *Wear today*, with undo.

### Money

**Shop the gaps** ranks products from an affiliate catalog by how many new outfits each would unlock with your clothes, weighted by colour and pushed down when it duplicates something you own. Outbound links carry affiliate tracking with a hashed user reference, never the raw user ID.

**Resale** lists items that were never worn or not worn for six months, suggests a price from what was paid, and writes a title and description for eBay, Vinted or Depop. Listings can be published, withdrawn or marked as sold. Sold items leave the wardrobe, suggestions and insights.

The **Pro plan** costs $7.99 a month in the demo pricing. The free plan allows 3 try-ons a month, 1 trip, 20 chat messages a day, 10 imports a month, 20 written listing drafts a month and 1 style profile. Past the draft allowance, listings are still drafted from a template instead of the language model. Pro removes those limits and allows several **style profiles**, such as "Work" or "Weekend", whose descriptions steer suggestions. Hitting a limit opens an upgrade prompt.

### Social

**Ask friends** creates a poll between two or more outfits and gives you a link. Friends vote without an account, and the public page shows only the outfit images, never item names, prices or wear data.

The **lookbook** is an opt-in public page at `/p/u/<handle>` with your chosen saved outfits. With a second opt-in you can appear in other people's **style twins**: people whose wardrobes are closest to yours in FashionCLIP space, with a feed of their recent lookbook outfits.

The **stylist marketplace** lists stylists with a price per review. You choose items, describe your goals and pay, and the stylist replies with named outfits from those items. A stylist sees only the requests sent to them and only the items in each one. Built-in demo stylists answer automatically. Any user can set up a stylist profile and answer from the **Stylist desk**.

### Insights and data

The **taste model** turns likes, dislikes, saved outfits and wears into a preference direction in FashionCLIP space, plus category and colour affinities. It reranks outfit suggestions and can be compared with and without its effect, or switched off. The **Your taste** page shows what it has learned.

The **sustainability dashboard** shows cost per wear, the share of the wardrobe worn recently, and estimated CO2 and water saved by rewearing instead of buying new. The footprint figures are labelled as estimates, and their sources are listed in `backend/app/moat/impact_factors.py`. A public impact card can be shared and turned off again.

### Developer API

The **B2B API** offers the models to other apps: categorise a garment image, remove a background, and score how well 2 to 6 items go together. Requests use an `X-API-Key` header. Keys are created and revoked on the **Developers** page, shown once, and stored as hashes. Each key has a per-minute rate limit and a monthly quota capped by the plan (free: 2 active keys, 30 requests a minute and 500 a month; Pro: 10 active keys, 600 a minute and 100,000 a month), and usage is recorded per endpoint. Image URLs are fetched only over https from public addresses, optionally limited to an allow-list.

```bash
curl -X POST https://YOUR-BACKEND/api/b2b/v1/categorize \
  -H "X-API-Key: sm_live_..." \
  -H "Content-Type: application/json" \
  -d '{"image_url": "https://cdn.example.com/shirt.jpg"}'
```

## Architecture

Style Matrix has three main parts: a React frontend, a FastAPI backend that runs the AI models, and Supabase, which provides login, photo storage and a PostgreSQL database with pgvector.

```mermaid
flowchart LR
    User([User]) --> FE

    subgraph Frontend["Frontend: React + Vite"]
        FE[Pages<br/>Today, Wardrobe, Outfit Ideas,<br/>Chat, Try-on, Shop, Social ...]
        SW[Service worker<br/>PWA and push]
    end

    subgraph Backend["Backend: FastAPI"]
        API[REST API]
        Auth[Token check<br/>using JWKS]
        Rules[Outfit rules<br/>and scoring]
        Feat[Feature modules<br/>daily, assistant, vision,<br/>money, social, moat]
        Prov[Providers<br/>mock or real]
        subgraph Models["AI models, loaded at startup"]
            ResNet[ResNet50<br/>category classifier]
            CLIP[FashionCLIP<br/>image and text embeddings]
            Compat[Compatibility model<br/>top + bottom score]
        end
        API --> Auth
        API --> Rules
        API --> ResNet
        API --> CLIP
        Rules --> Compat
        API --> Feat
        Feat --> Rules
        Feat --> Prov
    end

    subgraph External["Outside services, optional"]
        LLM[LLM API<br/>anthropic or openai]
        TryOn[Hosted try-on API]
        Others[Push, calendar, payments,<br/>affiliate, resale]
        Meteo[Open-Meteo]
    end

    subgraph Supabase["Supabase"]
        SAuth[Auth]
        Storage[Storage<br/>clothing photos]
        DB[(PostgreSQL<br/>with pgvector)]
    end

    FE -- "login" --> SAuth
    FE -- "upload photos" --> Storage
    FE -- "REST + login token" --> API
    Auth -- "signing keys" --> SAuth
    API -- "download photos" --> Storage
    API -- "items and embeddings" --> DB
    Prov --> LLM
    Prov --> TryOn
    Prov --> Others
    Feat -- "forecasts" --> Meteo
    Partner([Partner app]) -- "X-API-Key" --> API
    Cron([Scheduler]) -- "X-Cron-Secret" --> API
```

The newer features live in their own backend packages, listed under [Project structure](#project-structure). Anything that talks to an outside account goes through a provider in `backend/app/providers/`. Each provider has a mock that works with no keys, so the whole app runs locally as a demo, and a real one is chosen with an environment variable. Features change outfit suggestions through hooks in `backend/app/suggestion_hooks.py`: style profiles add words to the search, and the taste model reranks the results.

### Technology

| Layer | Technology |
|---|---|
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, Framer Motion, shadcn/ui |
| **Backend** | Python, FastAPI, SQLAlchemy, Alembic |
| **Database** | PostgreSQL with pgvector |
| **Login and storage** | Supabase Auth and Storage |
| **AI** | PyTorch, torchvision, Hugging Face Transformers |
| **Language model** | Provider-agnostic adapter: built-in mock, or the Anthropic or OpenAI SDK |
| **Integrations** | httpx for the try-on API and Open-Meteo, mock providers for the rest |
| **Delivery** | Docker, GitHub Actions, Hugging Face Spaces, installable PWA |

## How it works

### Adding clothes

The browser sends each photo to the backend to have its background removed, uploads the result to Supabase Storage, then sends its URL to the backend for analysis. The backend only accepts URLs from the project's own public storage. Photos are handled one at a time, so one bad photo doesn't stop the rest. Transparent images are placed on white before analysis, because that's closer to what the models were trained on.

```mermaid
sequenceDiagram
    actor User
    participant FE as Frontend
    participant S as Supabase Storage
    participant API as FastAPI
    participant AI as ResNet50 + FashionCLIP
    participant DB as PostgreSQL

    User->>FE: Choose photos
    FE->>API: POST /api/wardrobe/remove-background
    API-->>FE: Photo without its background
    FE->>S: Upload each photo
    S-->>FE: Public URLs
    FE->>API: POST /api/wardrobe/add-clothing
    API->>API: Check the login token and URLs
    API->>S: Download each photo
    API->>AI: Classify and embed
    AI-->>API: Category and 512-number embedding
    API->>DB: Save the items
    API-->>FE: Number added and failed
    FE-->>User: Show the result
```

### Getting outfit suggestions

```mermaid
flowchart TD
    A[Text prompt] --> B[FashionCLIP turns the prompt into an embedding,<br/>leaning 25% towards the weather and profile]
    B --> C{Asks for a dress,<br/>jumpsuit or similar?}
    C -- Yes --> D[Search full-body items]
    C -- No --> E[Search tops and bottoms]
    D --> F[Leave out items worn in the last 5 days<br/>Keep the 5 closest matches per slot]
    E --> F
    F --> G{Outfit type}
    G -- Top + bottom --> H[60% compatibility model<br/>40% prompt match]
    G -- Full body --> I[Prompt match]
    H --> K[Adjust for past likes and dislikes]
    I --> K
    K --> L[Keep the 5 best outfits]
    L --> J[Add the best shoes and accessory,<br/>and an outer layer if needed]
```

Prompt match is the cosine similarity between the prompt and the item, scaled so that 0.4 or above counts as a full match. For a top and bottom pair, the two items' prompt matches are averaged.

A reaction to the same outfit moves its score by 0.2. A new combination moves by up to 0.1, based on how its pieces were received in other outfits. The finishing pieces are added last, so they don't affect the ranking.

An outer layer is added when the prompt suggests one, such as "winter" or "interview", when it's below 15°C, or when it's raining or snowing. The browser rounds your location to about 1 km before asking Open-Meteo for the weather, and your location isn't sent to the backend.

### Wear tracking

"Wear today" records the time on each item and adds the outfit to your calendar. For the next 5 days, the item appears under *In the Wash* and isn't suggested. After that it returns to *Available* automatically, or sooner if you mark it as washed. Undoing a wear restores the item's earlier date, unless it has been washed or worn again since.

## AI models

| Model | Job | Trained on | Output | File |
|---|---|---|---|---|
| **ResNet50** | Classify a clothing photo | DeepFashion | 1 of 50 categories | `backend/app/ai/fashion_resnet50.pth` |
| **FashionCLIP** | Embed images and text in the same space | Pretrained: [`patrickjohncyh/fashion-clip`](https://huggingface.co/patrickjohncyh/fashion-clip) | 512 numbers | Downloaded on first start |
| **Compatibility model** | Score how well two items go together | Polyvore outfits | Score from 0 to 1 | `backend/data/polyvore/compatibility_model.pth` |
| **Silueta** | Remove photo backgrounds, through [rembg](https://github.com/danielgatis/rembg) | Pretrained | Photo with a transparent background | Downloaded on first use (44 MB) |

### Categories

IDs 0–49 are the ResNet50's classes. Before using it, FashionCLIP checks whether the photo shows shoes or an accessory, which get IDs 50 and 51.

| Slot | Examples |
|---|---|
| **Top** | Blouse, Hoodie, Sweater, Tee |
| **Layer** | Blazer, Coat, Jacket, Parka |
| **Bottom** | Chinos, Jeans, Shorts, Skirt |
| **Full body** | Dress, Jumpsuit, Kimono, Romper |
| **Shoes** | Shoes |
| **Accessory** | Bags, belts, hats, jewelry, watches |

The exact IDs for each slot are in `backend/app/outfit_rules.py`.

### Compatibility model design

It's a small neural network that joins the embeddings of two items and predicts whether they belong in the same outfit.

```mermaid
flowchart LR
    A[Item 1<br/>512 numbers] --> C[Join<br/>1024]
    B[Item 2<br/>512 numbers] --> C
    C --> D[Dense 512<br/>ReLU]
    D --> E[Dense 128<br/>ReLU]
    E --> F[Dense 1<br/>Sigmoid]
    F --> G[Score<br/>0 to 1]
```

## Database

```mermaid
erDiagram
    USERS ||--o{ CLOTHING_ITEMS : owns
    USERS ||--o{ FEEDBACK : gives
    USERS ||--o{ WEAR_EVENTS : logs
    USERS ||--o{ SAVED_OUTFITS : keeps
    CLOTHING_ITEMS ||--o{ WEAR_EVENTS : "worn in"

    USERS {
        int id PK
        string user_id UK "Supabase user ID"
    }
    CLOTHING_ITEMS {
        int id PK
        int user_id FK
        string name
        string image_url
        string category "Class ID 0-51"
        vector embedding "512 numbers"
        datetime last_worn_date
        float score
        float price
    }
    WEAR_EVENTS {
        int id PK
        int user_id FK
        int item_id FK
        string outfit_key "Shared by items worn together"
        datetime worn_at
        datetime previous_last_worn
    }
    SAVED_OUTFITS {
        int id PK
        int user_id FK
        string name
        json item_ids
        datetime created_at
    }
    FEEDBACK {
        int id PK
        int user_id FK
        json items
        string interaction_type
        float reward
        string weather
        string occasion
        string time_of_day
        float predicted_score
        datetime created_at
    }
```

The `feedback` table stores each like or dislike. Its weather and time columns aren't filled in yet.

`clothing_items` also has `color`, `brand`, `source` (upload, import or selfie), `purchased_at`, `created_at`, `resale_status` and `sold_at`. Items added by order import may have no embedding until a photo is added. The newer features add these tables, all owned by a user and deleted with them:

| Area | Tables |
|---|---|
| **Daily habit** | `user_settings`, `push_subscriptions`, `notifications`, `calendar_connections`, `calendar_events`, `trips`, `trip_packing_items` |
| **AI stylist** | `chat_conversations`, `chat_messages`, `import_batches`, `import_candidates`, `body_photos`, `tryon_jobs`, `selfie_logs` |
| **Money** | `subscriptions`, `checkout_sessions`, `billing_events`, `usage_counters`, `style_profiles`, `resale_listings`, `affiliate_clicks` |
| **Social** | `polls`, `poll_options`, `poll_votes`, `public_profiles`, `lookbook_entries`, `stylists`, `stylist_requests` |
| **Insights and data** | `taste_profiles`, `organizations`, `api_keys`, `api_usage` |

They are created by the migration `b7e3d1f0c2a4_add_startup_feature_tables.py`. Share links and API keys use random tokens, and API keys are stored only as SHA-256 hashes.

## API reference

Signed-in endpoints need a Supabase login token in the `Authorization: Bearer <token>` header, and only ever see the caller's own data. Endpoints under `/api/public/` need no login: they serve share links and webhooks, and are rate limited. The B2B API uses an `X-API-Key` header instead of a login. Interactive docs are at `/docs` while the backend is running.

A feature that is switched off answers `404` with *"This feature is turned off"*. A plan limit answers `402` with a `detail` such as `{"code": "limit_reached", "metric": "tryons", "limit": 3, "used": 3, "plan": "free"}`.

### Meta

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check. No login and no database |
| `GET` | `/api/features` | Which features are on, and whether each runs live, as a demo or not configured. No login |

### Wardrobe, suggestions and feedback

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/wardrobe/items` | List your clothes, newest first. Optional: `status`, `slot`, `limit`, `offset` |
| `PATCH` | `/api/wardrobe/items/{id}` | Change an item's category, name or price |
| `DELETE` | `/api/wardrobe/items/{id}` | Delete an item |
| `POST` | `/api/wardrobe/add-clothing` | Add clothes from storage URLs |
| `POST` | `/api/wardrobe/remove-background` | Send an image, up to 10 MB, and get a PNG back |
| `POST` | `/api/wardrobe/wear-today` | Mark your items as worn now |
| `POST` | `/api/wardrobe/undo-wear` | Undo a logged outfit |
| `POST` | `/api/wardrobe/wash` | Mark your items as washed |
| `GET` | `/api/wardrobe/history` | Outfits you wore. Optional: `start`, `end`, `limit`, `offset` |
| `GET` `POST` | `/api/wardrobe/saved-outfits` | List or create saved outfits |
| `DELETE` | `/api/wardrobe/saved-outfits/{id}` | Delete a saved outfit |
| `GET` | `/api/wardrobe/insights` | Wardrobe statistics |
| `POST` | `/api/recommendation/recommend` | Get outfit suggestions. `personalize: false` turns off profiles and the taste model |
| `POST` | `/api/feedback/` | Like or dislike an outfit |
| `POST` | `/api/user-profile` | Get the profile placeholder |

### Daily: `/api/daily`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` `PUT` | `/api/daily/settings` | Morning outfit time, time zone, location and personalisation |
| `POST` | `/api/daily/push/subscribe` | Save this browser's push subscription |
| `POST` | `/api/daily/push/unsubscribe` | Remove a push subscription |
| `POST` | `/api/daily/push/test` | Send a test notification |
| `GET` | `/api/daily/today` | Today's outfit and weather. Optional: `lat`, `lon` |
| `POST` | `/api/daily/today/wear` | Log today's outfit as worn |
| `GET` | `/api/daily/notifications` | Inbox |
| `POST` | `/api/daily/notifications/read-all` | Mark every notification as read |
| `POST` | `/api/daily/notifications/{id}/read` | Mark one notification as read |
| `DELETE` | `/api/daily/notifications/{id}` | Delete a notification |
| `GET` | `/api/daily/calendar/connections` | Connected calendars |
| `POST` | `/api/daily/calendar/sync` | Fetch events from connected calendars |
| `POST` | `/api/daily/calendar/{provider}/connect` | Start connecting `google` or `outlook`. Returns the authorisation URL |
| `POST` | `/api/daily/calendar/{provider}/callback` | Finish connecting with the returned `code` and `state` |
| `DELETE` | `/api/daily/calendar/{provider}` | Disconnect a calendar |
| `GET` `POST` | `/api/daily/events` | List upcoming events (optional `days`, default 14) or add one by hand |
| `POST` | `/api/daily/events/plan` | Plan outfits for upcoming events |
| `PATCH` `DELETE` | `/api/daily/events/{id}` | Edit or delete an event |
| `POST` | `/api/daily/events/{id}/plan` | Plan an outfit for one event |
| `POST` | `/api/daily/events/{id}/swap` | Suggest a different outfit |
| `PUT` | `/api/daily/events/{id}/outfit` | Set the outfit to your own choice of items |
| `POST` | `/api/daily/events/{id}/accept` | Accept the planned outfit |
| `GET` `POST` | `/api/daily/trips` | List trips or create one |
| `GET` `DELETE` | `/api/daily/trips/{id}` | Get or delete a trip |
| `POST` | `/api/daily/trips/{id}/regenerate` | Rebuild the capsule and day plans |
| `POST` | `/api/daily/trips/{id}/packing` | Add a packing list entry |
| `PATCH` `DELETE` | `/api/daily/trips/{id}/packing/{packing_id}` | Tick off, edit or remove a packing list entry |
| `POST` `DELETE` | `/api/daily/trips/{id}/share` | Create or turn off the share link |

### Assistant: `/api/assistant`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` `POST` | `/api/assistant/conversations` | List or start chat conversations |
| `GET` `PATCH` `DELETE` | `/api/assistant/conversations/{id}` | Read, rename or delete a conversation |
| `POST` | `/api/assistant/chat` | Send a message and get the reply as JSON |
| `POST` | `/api/assistant/chat/stream` | Send a message and get server-sent events: `conversation`, `tool`, `message` or `error`, then `done` |
| `POST` | `/api/assistant/imports/text` | Import from the text of an order email |
| `POST` | `/api/assistant/imports/screenshot` | Import from a screenshot, sent as base64 |
| `GET` | `/api/assistant/imports` | List imports. Optional: `status`, `limit` |
| `GET` | `/api/assistant/imports/{id}` | Get an import and its items |
| `POST` | `/api/assistant/imports/{id}/candidates` | Add an item to an import under review |
| `PATCH` `DELETE` | `/api/assistant/imports/{id}/candidates/{candidate_id}` | Edit or remove an item under review |
| `POST` | `/api/assistant/imports/{id}/confirm` | Add the selected items to the wardrobe |
| `POST` | `/api/assistant/imports/{id}/discard` | Discard an import |
| `GET` | `/api/assistant/forwarding-address` | Your order-forwarding email address |
| `POST` | `/api/assistant/forwarding-address/rotate` | Replace the forwarding address |
| `POST` | `/api/assistant/forwarding-address/demo` | Demo: act as if a sample order email arrived |

### Vision: `/api/vision`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` `POST` | `/api/vision/body-photos` | List or add body photos for try-on |
| `POST` | `/api/vision/body-photos/{id}/default` | Make a body photo the default |
| `DELETE` | `/api/vision/body-photos/{id}` | Delete a body photo |
| `GET` | `/api/vision/tryon/status` | Whether try-on is configured, and your usage |
| `GET` `POST` | `/api/vision/tryon/jobs` | List try-ons or start one from `item_ids` or a `saved_outfit_id` |
| `GET` `DELETE` | `/api/vision/tryon/jobs/{id}` | Check a try-on's progress or delete it |
| `POST` | `/api/vision/selfie/analyze` | Send a selfie as the request body and get matching items |
| `GET` | `/api/vision/selfie/logs` | List selfie logs |
| `GET` | `/api/vision/selfie/logs/{id}` | Get a selfie log |
| `POST` | `/api/vision/selfie/logs/{id}/confirm` | Log the confirmed items as worn |
| `POST` | `/api/vision/selfie/logs/{id}/undo` | Undo the logged wear |
| `POST` | `/api/vision/selfie/logs/{id}/discard` | Discard a selfie log |

### Money: `/api/money`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/money/shop/gaps` | Products ranked by outfits unlocked. Optional: `slot`, `limit` |
| `POST` | `/api/money/shop/click` | Record a product click and get the tracked link |
| `GET` | `/api/money/shop/clicks` | Your product clicks |
| `GET` | `/api/money/resale/candidates` | Items worth reselling, with suggested prices |
| `GET` | `/api/money/resale/items/{item_id}` | A resale quote for any of your items |
| `POST` | `/api/money/resale/drafts` | Write a listing draft for a platform |
| `GET` | `/api/money/resale/listings` | Your listings. Optional: `status` |
| `PATCH` | `/api/money/resale/listings/{id}` | Edit a listing |
| `POST` | `/api/money/resale/listings/{id}/publish` | Publish a listing |
| `POST` | `/api/money/resale/listings/{id}/sold` | Mark a listing as sold |
| `POST` | `/api/money/resale/listings/{id}/withdraw` | Withdraw a listing |
| `GET` | `/api/money/plan` | Your current plan, for the plan badge |
| `GET` | `/api/money/billing` | Plans, subscription and billing mode |
| `POST` | `/api/money/billing/checkout` | Start a checkout for Pro |
| `GET` | `/api/money/billing/checkout/{session_id}` | Check a checkout session |
| `POST` | `/api/money/billing/checkout/{session_id}/confirm` | Demo: complete the checkout |
| `POST` | `/api/money/billing/checkout/{session_id}/cancel` | Cancel a checkout |
| `POST` | `/api/money/billing/portal` | Get the billing portal link |
| `POST` | `/api/money/billing/cancel` | Demo: cancel Pro at the end of the period, or at once |
| `POST` | `/api/money/billing/resume` | Demo: undo a pending cancellation |
| `GET` `POST` | `/api/money/profiles` | List or create style profiles |
| `PATCH` `DELETE` | `/api/money/profiles/{id}` | Edit or delete a style profile |
| `POST` | `/api/money/profiles/{id}/activate` | Use a style profile for suggestions |
| `POST` | `/api/money/profiles/deactivate` | Stop using style profiles |

### Social: `/api/social`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` `POST` | `/api/social/polls` | List your polls or create one |
| `GET` `DELETE` | `/api/social/polls/{id}` | Results of a poll, or delete it |
| `POST` | `/api/social/polls/{id}/close` | Close a poll |
| `GET` `PUT` `DELETE` | `/api/social/profile` | Your public profile |
| `GET` | `/api/social/handles/{handle}/available` | Check whether a handle is free |
| `GET` `POST` | `/api/social/lookbook` | List or add lookbook entries |
| `PATCH` `DELETE` | `/api/social/lookbook/{entry_id}` | Edit a caption or remove an entry |
| `PUT` | `/api/social/lookbook/order` | Reorder the lookbook |
| `GET` | `/api/social/twins` | Your style twins |
| `GET` | `/api/social/twins/feed` | Recent outfits from your style twins |
| `GET` | `/api/social/stylists` | List stylists |
| `GET` | `/api/social/stylists/{id}` | A stylist's profile |
| `GET` `POST` | `/api/social/stylist-requests` | List or create review requests |
| `GET` | `/api/social/stylist-requests/{id}` | A review request and its reply |
| `POST` | `/api/social/stylist-requests/{id}/pay` | Pay for a review |
| `POST` | `/api/social/stylist-requests/{id}/cancel` | Cancel a request the stylist hasn't started |
| `GET` `PUT` | `/api/social/stylist-profile` | Your own stylist profile |
| `GET` | `/api/social/desk/requests` | Requests sent to you as a stylist |
| `GET` | `/api/social/desk/requests/{id}` | One request sent to you |
| `POST` | `/api/social/desk/requests/{id}/start` | Start a review |
| `POST` | `/api/social/desk/requests/{id}/reply` | Reply with outfits |

### Insights Plus: `/api/moat`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/moat/taste` | What the taste model has learned |
| `POST` | `/api/moat/taste/recompute` | Rebuild the taste model now |
| `PUT` | `/api/moat/taste/settings` | Turn personalised ranking on or off |
| `POST` | `/api/moat/taste/compare` | Suggestions with and without the taste model |
| `GET` | `/api/moat/impact` | Sustainability dashboard |
| `POST` `DELETE` | `/api/moat/impact/share` | Create or turn off the public impact card link |
| `GET` | `/api/moat/developer` | Your organisation and API keys |
| `PUT` | `/api/moat/developer/organization` | Create or rename the organisation |
| `POST` | `/api/moat/developer/keys` | Create an API key. The full key is shown once |
| `DELETE` | `/api/moat/developer/keys/{key_id}` | Revoke an API key |
| `GET` | `/api/moat/developer/usage` | API usage per day, endpoint and key |

### Public: `/api/public`

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/public/daily/cron/send-due-notifications` | Send due morning outfits. Needs `X-Cron-Secret` |
| `GET` | `/api/public/daily/trips/{token}` | A shared trip |
| `POST` | `/api/public/assistant/inbound-email` | Where a mail provider posts forwarded order emails |
| `POST` | `/api/public/money/webhooks/payments` | Payment provider webhook, signed with `PAYMENTS_WEBHOOK_SECRET` |
| `GET` | `/api/public/social/polls/{token}` | A poll for voting |
| `POST` | `/api/public/social/polls/{token}/vote` | Vote. The browser sends a random `X-Voter-Token` so each browser votes once |
| `GET` | `/api/public/social/u/{handle}` | A public lookbook |
| `GET` | `/api/public/moat/impact/{token}` | A shared impact card |

### B2B API: `/api/b2b/v1`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/b2b/v1/me` | The calling key, its limits and usage |
| `POST` | `/api/b2b/v1/categorize` | Categorise a garment image from `image_url` |
| `POST` | `/api/b2b/v1/remove-background` | Remove an image's background and get a PNG back |
| `POST` | `/api/b2b/v1/compatibility` | Score 2 to 6 `image_urls` from 0 (clash) to 1 (great match) |

### Examples

**Example: add clothing**

`POST /api/wardrobe/add-clothing`

```json
{ "imageUrls": ["https://YOUR-PROJECT.supabase.co/storage/v1/object/public/YOUR-BUCKET/shirt.png"] }
```

Response:

```json
{ "response": "Images created", "added": 1, "failed": 0, "status_code": 201 }
```

**Example: get suggestions**

`POST /api/recommendation/recommend`

`weather`, `profile` and `personalize` are optional. They're sent in the request body so that personal details stay out of URLs and server logs.

```json
{
  "prompt": "casual weekend",
  "weather": { "temperature": 8, "condition": "rain" },
  "profile": { "gender": "female", "body_type": "curvy", "skin_tone": "deep", "height": 155 }
}
```

Response:

```json
{
  "recommendations": [
    {
      "score": 0.47,
      "outfit": {
        "top": { "id": 5, "url": "https://..." },
        "bottom": { "id": 6, "url": "https://..." },
        "shoes": { "id": 9, "url": "https://..." }
      }
    }
  ],
  "status_code": 200
}
```

## Project structure

```text
style-matrix/
├── .github/workflows/
│   ├── ci.yml                     Tests, lint and build on each pull request
│   └── sync_to_hf.yml             Syncs main to Hugging Face Spaces
├── backend/
│   ├── alembic/                   Database migrations
│   ├── app/
│   │   ├── ai/                    Classifier model and training code
│   │   │   └── recommendation/    Compatibility model and training code
│   │   ├── assistant/             Chat stylist and order import
│   │   ├── daily/                 Morning outfit, calendar planning and trip packing
│   │   ├── moat/                  Taste model, sustainability numbers and B2B API
│   │   ├── money/                 Shop the gaps, resale, billing and style profiles
│   │   ├── providers/             LLM, try-on, push, calendar, payments, affiliate
│   │   │                          and resale providers, each with a mock
│   │   ├── routes/                API endpoints, one file per router
│   │   ├── schemas/               Request and response shapes
│   │   ├── social/                Polls, lookbook and style twins, stylist marketplace
│   │   ├── vision/                Try-on jobs and selfie matching
│   │   ├── background.py          Background removal
│   │   ├── config.py              Settings and feature switches from the environment
│   │   ├── crud.py                Database helpers
│   │   ├── database.py            Database connection
│   │   ├── deps.py                Shared dependencies: current user, feature switch, cron secret
│   │   ├── entitlements.py        Plans, limits and usage counters
│   │   ├── main.py                FastAPI app, CORS and routers
│   │   ├── models.py              Database tables
│   │   ├── outfit_rules.py        Outfit slots, layering, hints and feedback rules
│   │   ├── ratelimit.py           In-memory rate limiter
│   │   ├── services.py            Login check and outfit scoring
│   │   ├── suggestion_hooks.py    Hooks that let features steer and rerank suggestions
│   │   ├── tokens.py              Random tokens and hashing
│   │   ├── util.py                Classification and embeddings
│   │   ├── wardrobe_ops.py        Shared wardrobe helpers, such as logging a wear
│   │   └── weather.py             Open-Meteo geocoding and forecasts
│   ├── data/polyvore/             Outfit data and model files
│   └── tests/                     Backend tests, one file per feature area
├── docs/images/                   README screenshots
├── frontend/
│   ├── helper.ts                  Upload helper
│   ├── public/                    PWA manifest, icon and service worker
│   └── src/
│       ├── components/            Pages, one file per route
│       │   ├── assistant/         Chat parts and streaming
│       │   ├── daily/             Today page parts, notifications and trips
│       │   ├── moat/              Charts and the impact card
│       │   ├── money/             Style profile editor and switcher
│       │   ├── shell/             Command palette, appearance settings, home redirect
│       │   ├── social/            Poll composer, item picker, lookbook and stylist parts
│       │   ├── vision/            Body photos, outfit board and wardrobe picker
│       │   └── ui/                Shared UI components
│       ├── context/               Login state and toast messages
│       ├── hooks/                 API requests
│       └── lib/                   Supabase client, categories, weather, theme, feature
│                                  flags, navigation, and helpers per feature area
└── Dockerfile                     Backend image for deployment
```

## Getting started

### Prerequisites

- Python 3.11 or 3.12
- Node.js 22
- Git and [Git LFS](https://git-lfs.com)
- A [Supabase](https://supabase.com) project with:
  - Email login enabled
  - Asymmetric (ES256) JWT signing keys, because the backend verifies tokens through JWKS
  - A public storage bucket for clothing photos, with a policy that lets logged-in users delete files if photos should be removed along with their items
  - A public storage bucket named `profiles` for avatars
  - The `vector` extension available, which Supabase includes

### 1. Get the code and model files

```bash
git clone https://github.com/MohamedAazil/style-matrix.git
cd style-matrix
git lfs install
git lfs pull
```

### 2. Start the backend

```bash
cd backend
python -m venv venv
```

Activate the environment:

```bash
venv\Scripts\activate        # Windows
source venv/bin/activate     # macOS and Linux
```

Then install, configure and run it:

```bash
pip install -r requirements.txt
cp .env.example .env         # then fill in your values
alembic upgrade head
uvicorn app.main:app --port 8000
```

The first start downloads FashionCLIP from Hugging Face, which can take a few minutes. The first background removal downloads its model and sets up its libraries, so that photo takes longer than the rest.

### 3. Start the frontend

In a second terminal:

```bash
cd frontend
npm ci
cp .env.example .env         # then fill in your values
npm run dev
```

Open http://localhost:5173.

### Environment variables

Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env`, then fill in at least the database and Supabase values. Everything else has a default that runs the app in demo mode. Every variable is described under [Configuration](#configuration).

## Configuration

### Backend: `backend/.env`

**Core**

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | none | Database address. It must start with `postgresql+psycopg://`. |
| `SUPABASE_URL` | none | Your Supabase project URL, used to verify login tokens. |
| `ALLOWED_ORIGINS` | port 5173 on localhost | Comma-separated frontend addresses allowed to call the API. |
| `TRUSTED_PROXY_COUNT` | `0` | How many reverse proxies sit in front of the API. With `0`, `X-Forwarded-For` is ignored and rate limits use the connecting address. Set it to the exact number of proxies, which is `1` on Hugging Face Spaces. Too high a value lets clients fake their address. |
| `APP_PUBLIC_URL` | `http://localhost:5173` | Public address of the frontend, used in share links and checkout redirects. |
| `CRON_SECRET` | empty | Shared secret a scheduler sends as `X-Cron-Secret`. Job endpoints refuse every call while it's empty. |
| `OAUTH_STATE_SECRET` | random per process | HMAC key that signs the state in calendar connect links. Set it in production: without it, links in progress stop working after a restart and differ between workers. |
| `FEATURE_<NAME>` | `true` | Set to `false` to switch a feature off. Names: `DAILY_PUSH`, `CALENDAR_SYNC`, `TRIPS`, `CHAT_STYLIST`, `ORDER_IMPORT`, `TRY_ON`, `SELFIE_LOGGING`, `SHOPPING`, `RESALE`, `BILLING`, `POLLS`, `LOOKBOOK`, `STYLISTS`, `TASTE_MODEL`, `SUSTAINABILITY`, `B2B_API`. |

**Language model**

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock`, `anthropic` or `openai`. Any other value is treated as `mock`. |
| `LLM_API_KEY` | empty | API key for the chosen provider. |
| `LLM_MODEL` | none | The provider's model ID. There is no default model, so it must be set for a real provider. |
| `LLM_BASE_URL` | empty | Optional compatible endpoint in place of the provider's default. |
| `LLM_MAX_TOKENS` | `1024` | Upper limit on the length of each reply. |

**Virtual try-on**

| Variable | Default | Description |
|---|---|---|
| `TRYON_API_TOKEN` | empty | Token for the hosted predictions API. |
| `TRYON_MODEL_VERSION` | empty | Version ID of the try-on model to run. |
| `TRYON_API_URL` | `https://api.replicate.com/v1` | Base address of the predictions API. |
| `TRYON_INPUT_KEYS` | `human_img`, `garm_img`, `garment_des`, `category` | Maps our input names to the model's, for example `person=human_img,garment=garm_img`. |

**Providers and integrations**

| Variable | Default | Description |
|---|---|---|
| `PUSH_PROVIDER` | `mock` | Delivers morning outfits and other notifications to devices. |
| `CALENDAR_PROVIDER` | `mock` | Connects Google and Outlook calendars. |
| `PAYMENTS_PROVIDER` | `mock` | Pro checkout, billing portal and stylist payments. |
| `AFFILIATE_PROVIDER` | `mock` | Product catalog and tracked links for Shop the gaps. |
| `RESALE_PROVIDER` | `mock` | Publishes listings to eBay, Vinted and Depop. |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | empty | Web Push keys for a real push provider. The public key is also served to the frontend by `/api/features`. |
| `PAYMENTS_WEBHOOK_SECRET` | empty | Verifies payment webhooks. While it's empty, the webhook endpoint answers `503` and accepts nothing. |
| `PAYMENTS_WEBHOOK_INSECURE_DEMO` | `false` | Local demos only: accepts unsigned webhooks when no secret is set. Never turn it on in production. |
| `IMPORT_EMAIL_DOMAIN` | `import.stylematrix.example` | Domain of the order-forwarding addresses. |
| `B2B_ALLOWED_IMAGE_HOSTS` | empty | Hosts the B2B API may download images from, comma separated. A leading `.` also allows subdomains, such as `.shopcdn.com`. Empty allows any public https host. |

### Frontend: `frontend/.env`

| Variable | Default | Description |
|---|---|---|
| `VITE_SUPABASE_URL` | none | Your Supabase project URL. It must match the backend's `SUPABASE_URL`. |
| `VITE_SUPABASE_ANON_KEY` | none | Your Supabase public anon key. |
| `VITE_BACKEND_URL` | none | Backend address, such as `http://127.0.0.1:8000`. |
| `VITE_IMAGE_BUCKET_NAME` | none | Public storage bucket for clothing photos. |
| `VITE_VAPID_PUBLIC_KEY` | empty | Optional Web Push public key, matching `VAPID_PUBLIC_KEY`. The backend also serves it. |

### Choosing a language model

The chat stylist, order import, calendar event classification and resale listing text go through one adapter in `backend/app/providers/llm.py`. It doesn't depend on a provider:

- `LLM_PROVIDER=mock`, the default, needs no key. It answers with built-in rules and still calls the same tools as a real model, so the features behave the same way with simpler answers. Screenshot import returns clearly marked sample items.
- `LLM_PROVIDER=anthropic` or `LLM_PROVIDER=openai` uses that provider's official SDK. Set `LLM_API_KEY` and `LLM_MODEL`. No model ID is written anywhere in the code, so without `LLM_MODEL` the app stays on the mock.

```bash
LLM_PROVIDER=openai
LLM_API_KEY=YOUR-KEY
LLM_MODEL=your-model-id
```

`GET /api/features` reports which provider is answering.

### Virtual try-on

Try-on calls a hosted predictions API in the style of Replicate: it creates a prediction with `TRYON_MODEL_VERSION` and polls it until it finishes. It runs once `TRYON_API_TOKEN` and `TRYON_MODEL_VERSION` are both set. Most try-on models render one garment at a time, so an outfit is rendered as a chain, each garment going onto the previous result. If the model uses different input names, set `TRYON_INPUT_KEYS`.

Without those variables, try-on shows a flat-lay board of the chosen items instead, and the preview doesn't count towards the free plan's monthly try-ons.

### Demo mode

These integrations need accounts with outside services, so the repository ships mocks for them. Each runs with no keys and is labelled *Demo mode* in the app.

| Integration | What the mock does |
|---|---|
| **Payments** | Checkout opens a demo page in the app, where you confirm or cancel. The billing portal link goes back to the Plans page, which has demo cancel and resume buttons. Stylist payments always succeed. |
| **Calendar** | Connecting skips the sign-in and adds `demo.user@gmail.com` or `demo.user@outlook.com`, with 10 sample events over the next 14 days. |
| **Web push** | Records each message instead of sending it. Notifications still appear in the in-app Inbox. |
| **Affiliate catalog** | 40 sample products with placeholder images. Links point to example shop addresses with tracking parameters. |
| **Resale platforms** | Publishing returns a listing address under `demo.<platform>.example`. Nothing is posted. |
| **Language model** | Rule-based answers, as described above. |

To plug in a real service, write a class with the same methods as the mock in `backend/app/providers/` and register it under a name:

```python
# For example, in a new module imported at startup
from app.providers import payments

class StripePayments:
    name = "stripe"
    # create_checkout_session, retrieve_checkout_session, create_portal_url,
    # parse_webhook and charge, with the signatures in payments.py

payments.registry.register("stripe", StripePayments)
```

Then select it with the matching variable, such as `PAYMENTS_PROVIDER=stripe`. Each provider file starts with the interface it expects: `push.py`, `calendar.py`, `payments.py`, `affiliate.py` and `resale.py`. An unknown name falls back to the mock and logs a warning.

### Morning outfit scheduler

The backend doesn't run timers. Morning outfits are sent when a scheduler calls the cron endpoint with the `X-Cron-Secret` header. Call it every 15 minutes or so: each user is sent their outfit once per local day, within 3 hours of their chosen time, so a missed run is caught by the next one.

```bash
curl -X POST https://YOUR-BACKEND/api/public/daily/cron/send-due-notifications \
  -H "X-Cron-Secret: $CRON_SECRET"
```

The answer counts what happened, such as `{"checked": 12, "sent": 3, "skipped": 9, "failed": 0}`. Any scheduler works, such as cron, a GitHub Actions schedule or a hosted cron service. A crontab line:

```text
*/15 * * * * curl -fsS -X POST https://YOUR-BACKEND/api/public/daily/cron/send-due-notifications -H "X-Cron-Secret: YOUR-SECRET"
```

## Testing

The backend tests replace the AI models with stand-ins, so they run quickly without PyTorch. They do need a PostgreSQL database with pgvector, and **they empty its tables, so only use a throwaway database.**

```bash
cd backend
pip install -r requirements-test.txt
export DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/THROWAWAY_DATABASE
alembic upgrade head
python -m pytest tests
```

For the frontend:

```bash
cd frontend
npm run lint
npm run build
```

The tests use the mock providers and a stand-in for Open-Meteo, so they never call an outside service and need no keys.

CI runs all of these on every pull request, and also checks that the migrations match the database models.

## Deployment

The backend deploys to [Hugging Face Spaces](https://huggingface.co/spaces) as a Docker container on port 7860. Each push to `main` syncs to the Space through `.github/workflows/sync_to_hf.yml`, which needs these repository settings:

| Setting | Type | Description |
|---|---|---|
| `HF_TOKEN` | Secret | Hugging Face access token |
| `HF_USERNAME` | Variable | Hugging Face username |
| `HF_SPACE_NAME` | Variable | Name of the Space |

Set the backend environment variables on the Space, including:

- `ALLOWED_ORIGINS` with the address of the live frontend
- `APP_PUBLIC_URL` with the same address, so share links and checkout redirects point to it
- `TRUSTED_PROXY_COUNT=1`, because a Space sits behind one proxy
- `CRON_SECRET`, and a scheduler that calls the [morning outfit endpoint](#morning-outfit-scheduler)
- `LLM_*`, `TRYON_*` and provider variables for anything that should run live rather than as a demo

The frontend must be served over HTTPS for the service worker, installation and push notifications to work.

Run `alembic upgrade head` against the live database when deploying a version with new migrations. The app needs the matching tables to work. The newer features need migration `b7e3d1f0c2a4`.

## Training the models

Pretrained model files come with the repository, so you only need this to retrain them. The training images aren't included, so download these first:

- **Classifier:** [DeepFashion](https://mmlab.ie.cuhk.edu.hk/projects/DeepFashion.html) images and label files, placed in `backend/data/`
- **Compatibility model:** Polyvore images and `category_id.txt`, placed in `backend/data/polyvore/`

**Train the classifier:**

```bash
cd backend/app/ai
python train.py
python evaluate.py
```

**Train the compatibility model.** Run these in order, from the folders shown:

```bash
cd backend/app/ai/recommendation
python preprocess_items.py             # Build items.csv

cd ..
python generate_clip_embeddings.py     # Embed each item

cd recommendation
python generate_candidates.py          # Build matching and random pairs
python train_compatibility_model.py    # Train and save the model
```

## Known limitations

- **Recommendation accuracy:** given an outfit and 4 same-category options, the current compatibility model picks the right item about 58% of the time, against 25% by chance. That's probably optimistic, because `preprocess_items.py` mixes the train, validation and test outfits, and only about 23% of Polyvore items were embedded. A clean retrain is the biggest available improvement.
- **Tuning:** the 60/40 scoring split and the 0.4 similarity cap are starting values and need testing with real wardrobes.
- **Category accuracy:** on the 12 photos in the walkthrough, 8 first labels were right, including the shoes and the bag. That's far too few photos to give a real accuracy figure, and wrong labels should be expected. They can be corrected on the wardrobe page. Older items keep their existing category.
- **Influence of weather and profile:** these only nudge the text search, and they're not a fashion rule system. With a small wardrobe they may change the scores without changing the order.
- **Match percentage:** it's a relative score for comparing outfits, not a calibrated probability.
- **Full-body items:** they're only suggested when the prompt names one, such as "dress".
- **Failed uploads:** photos that can't be processed stay in storage.
- **Insights:** wears only count from when wear history was added, so earlier wears aren't included.
- **Demo integrations:** payments, calendar, web push, the affiliate catalog, resale platforms and stylist payments only have mock providers. Real ones have to be written against the interfaces in `backend/app/providers/` before any money moves or anything is posted.
- **Single-process state:** the rate limiter, and the taste model's change check and run history, are kept in process memory. With several workers each keeps its own copy, so rate limits are per worker. A shared store such as Redis is needed before scaling out.
- **Try-on results:** the rendered image stays at the address the try-on service returns and isn't copied to Supabase Storage, so it may expire.
- **Selfie matching:** it assumes a head-to-toe photo and cuts it into fixed body regions. Close-ups, sitting poses or unusual framing give poor matches, which is why each match has to be confirmed.
- **Order import:** imported items without a photo use a placeholder image from placehold.co and have no embedding, so they aren't suggested in outfits until a photo is added. The inbound-email webhook relies on the unguessable address and a rate limit, and doesn't check a mail provider's signature.
- **Stylist requests:** cancelling a paid request doesn't issue a refund.
- **Polls:** there's no notification when a poll expires.
- **Sustainability:** footprint figures are rough averages per garment type, and money is always shown in US dollars.
- **Category names:** they're kept in `frontend/src/lib/categories.ts`, `backend/app/assistant/catalog.py` and `backend/app/moat/categories.py`, which must be changed together.
- **Not built yet:** retraining the compatibility model from feedback, Google login, and password reset.

## Photo credits

The screenshots show these photos from [Wikimedia Commons](https://commons.wikimedia.org), resized and with their backgrounds removed. Each photo stays under its own licence, and the people credited haven't endorsed this project.

| Photo | Credit | Licence |
|---|---|---|
| [White tee](https://commons.wikimedia.org/wiki/File:Ringflash_Tshirt_Blank_Template_(3214240974).jpg) | THOR | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0) |
| [Grey sweater](https://commons.wikimedia.org/wiki/File:Jersei-coll-alt.jpg) | Joan Rocaguinard | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0) |
| [Patterned sweater](https://commons.wikimedia.org/wiki/File:Dale_of_Norway_sweater.jpg) | Menswear Market | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0) |
| [Blue shirt](https://commons.wikimedia.org/wiki/File:Blue_Business_Shirt.jpg) | ChristianGlaeser | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0) |
| [Black blazer](https://commons.wikimedia.org/wiki/File:Blazer_(139219706).jpg) | hobvias sudoneighm | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0) |
| [Dark jeans](https://commons.wikimedia.org/wiki/File:501xx-back.jpg) | Tokunori | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |
| [Blue jeans](https://commons.wikimedia.org/wiki/File:Acne_Jeans_Nye_cowboybukser.jpg) | Jane Mejdahl | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0) |
| [Black trousers](https://commons.wikimedia.org/wiki/File:Cal%C3%A7a,_Acervo_do_Museu_Paulista_da_USP_(1).jpg) | José Rosael, Hélio Nobre, Museu Paulista da USP | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |
| [Red dress](https://commons.wikimedia.org/wiki/File:1949_Norman_Norell_red_silk_dress_with_cartridge_pleated_skirt_02.jpg) | Rhode Island School of Design Museum | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [Summer dress](https://commons.wikimedia.org/wiki/File:Japon_en_bolero_in_Brabants_bont,_objectnr_68711-1-2(2).JPG) | Museum Rotterdam | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0) |
| [Sneakers](https://commons.wikimedia.org/wiki/File:Paar_sneakers,_Onitsuka,_Tiger,_objectnr_91283-1-2.JPG) | Museum Rotterdam | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0) |
| [Leather bag](https://commons.wikimedia.org/wiki/File:Weekender4.jpg) | Jochen70 | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0) |

The screenshots that include the CC BY-SA photos are shared under the same licence terms.

## Contributors

- [Mohamed Aazil](https://github.com/MohamedAazil)
- [Nithin](https://github.com/nithinskumar866)
- [Akash R J](https://github.com/AKASH-RJ)
