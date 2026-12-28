# What Experts Skip

Finds the steps an expert's written instructions leave out. It compares the
instructions with a video of the same task, asks the author about at most three
missing actions, and adds only what the author approves.

**Current state: setup only.** You can run the server, a status page and the tests.
Adding a manual or a video, calling the model and reviewing questions are not built yet.
Detection results: not measured.

## Requirements

- [Git](https://git-scm.com/)
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (installs Python 3.12 if you do not have it)
- [Node.js](https://nodejs.org/) 24

You do not need to install ffmpeg. The backend uses the ffmpeg on your PATH, or a copy
that is installed with its Python packages. No API key is needed for this stage.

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

On Windows, clone into a short path such as `C:\dev`. `npm run build` fails when file paths
go over 260 characters.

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
