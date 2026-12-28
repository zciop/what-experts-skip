# What Experts Skip

Finds the steps an expert's written instructions leave out. It compares the
instructions with a video of the same task, asks the author about at most three
missing actions, and adds only what the author approves.

**Current state: early build.** An author can add a manual and a video, answer the questions
and approve changes. Beginners get a guide for the phone, and a built-in test compares it with
the original instructions. Without an API key the questions are made up and marked MOCK.
Detection results and results with beginners: not measured.

## Requirements

- [Git](https://git-scm.com/)
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (installs Python 3.12 if you do not have it)
- [Node.js](https://nodejs.org/) 24

You do not need to install ffmpeg. The backend uses the ffmpeg on your PATH, or a copy
that is installed with its Python packages. Without an API key everything still runs, with
made-up answers marked MOCK.

## Run it

```
git clone https://github.com/zciop/what-experts-skip.git
```

Start the backend in one terminal, from the `what-experts-skip` folder:

```
cd backend
uv sync --locked
uv run --locked uvicorn app.main:app --port 8000
```

Start the page in a second terminal, from the `what-experts-skip` folder:

```
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. The page starts in English and can be switched to Korean.

After `npm run build` the backend also serves the page, so <http://localhost:8000> is enough.

## Check what the model can see

Run this from the `what-experts-skip` folder:

```
uv run --project evals python -m evals.pilot
```

Without a key and videos it does a MOCK run, which only proves that the parts are connected.
For a real run:

1. Put your key in `.env` (see [Settings](#settings)).
2. Create the folder `data/pilot/` and copy `evals/pilot/cases.example.json` there as
   `cases.json`. Edit the expected actions and times.
3. Put the three MP4 files, each two minutes or shorter, in the same folder.

The videos are sent to Nebius Token Factory. Use only videos you have permission to send.
The manual and the expected action are never sent.

Then judge the answers next to the videos. The decision for the next step appears there:

```
uv run --project evals python -m evals.pilot review
```

The video itself is sent first. If the API refuses or ignores it, the program sends still
images with time labels instead and records that. Use `--input video` or `--input frames` to
choose one. Results, with the model's original answers, are saved in `evals/results/pilot/`.

## Compare the three methods

This runs three ways of finding missing actions once on each of the same three videos:

- `text_only`: the manual alone
- `S`: the video and the manual in one request
- `D`: the video first, then a comparison with the manual, then a second look at each candidate

```
uv run --project evals python -m evals.compare
```

It uses the videos and `cases.json` from the check above, and does a MOCK run without them. If
that check had to send still images, add `--media frames`. Each method returns at most three
questions. The answers are not scored here, so detection results stay not measured.

## Run the technical test

This made-up run checks the whole path, from clips to the decision. It sends nothing and measures nothing:

```
uv run --project evals python -m evals.bench mock
```

The rules, pass marks and real steps are in [docs/evaluation.md](docs/evaluation.md).

## Run the tests

Run each block from the `what-experts-skip` folder.

```
cd backend
uv run --locked pytest
```

```
cd evals
uv run --locked pytest
```

```
cd frontend
npm ci
npm test
npm run build
```

The browser test registers a task, answers the questions and approves a change at desktop and
phone size. It needs Chrome:

```
cd frontend
npm run test:e2e
```

On Windows, clone into a short path such as `C:\dev`. The build and ffmpeg fail when file
paths go over 260 characters.

## Settings

Every setting has a default. To change one, copy `.env.example` to `.env` in the
repository root and edit the copy. `.env` is ignored by Git. Keep your API key there and
nowhere else.

## Folders

| Folder | Contents |
|---|---|
| `backend/` | Python 3.12, FastAPI, SQLite, ffmpeg |
| `frontend/` | React, TypeScript, Vite |
| `evals/` | Evaluation code. Mock results are never counted as measured |
| `docs/` | Public notes, including [decisions](docs/decisions.md) (Korean) |

## License

[MIT](LICENSE)
