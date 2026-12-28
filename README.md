# What Experts Skip

Turn what you can do into what others can learn.

People who know a task well forget to write down the things their hands do by themselves.
A beginner follows every written step and still fails. What Experts Skip compares written
instructions with a video of the same task, finds actions the instructions never mention, and
asks the author about at most three of them. Only what the author approves goes into the guide.

**Result so far: not measured.** No real model call has been made yet.

**Demo:** not online yet. [Run it on your computer](#run-it) in a few minutes. No key is needed for the example.

![The start page shows a manual next to a question about an action it leaves out. The example is marked MOCK.](docs/images/start.png)

## How it works

1. The author adds instructions, a way to tell that the task is done, and one video of up to two minutes.
2. Nemotron looks at the video and the instructions, and lists actions that are visible but not written.
3. Fixed rules drop anything unclear, already written or not visible. At most three questions stay.
4. The author watches each scene and answers: always needed, sometimes needed, just a habit, or not sure.
5. The author approves, edits or rejects each new sentence. Original steps are never deleted.
6. A beginner gets a guide for the phone, with the scene for each new step.

If there is nothing to ask, the page says so, and also says that this does not prove the instructions are complete.
What the video shows, what the author said, and what happened when a step was left out are stored and shown separately.

## Results

"Not measured" stays in this table until there is a real number. Misses and results against us go in too.
MOCK runs are never counted.

### Finding a missing action

40 clips with one deleted step and 20 with complete instructions. Rules and pass marks were fixed first: [docs/evaluation.md](docs/evaluation.md).

| | Instructions only (`text_only`) | Video and instructions together (`S`) | Video first, then compare (`D`) |
|---|---|---|---|
| Found the action, of 40 | Not measured | Not measured | Not measured |
| Found it with the right scene, of 40 | Does not apply | Not measured | Not measured |
| Missed, of 40 | Not measured | Not measured | Not measured |
| Needless questions, over 20 complete manuals | Not measured | Not measured | Not measured |
| Cost per video | Not measured | Not measured | Not measured |
| Waiting time per video | Not measured | Not measured | Not measured |

### Helping beginners

Half of the beginners get the original instructions and the full video. The other half get the guide.
Anyone who does not finish, or needs help, counts with the full time limit.

| | Original instructions and full video | Guide |
|---|---|---|
| People | Not measured | Not measured |
| Finished correctly without help | Not measured | Not measured |
| Average time with the limit | Not measured | Not measured |

## What Nebius and Nemotron do

| | |
|---|---|
| Model | `nvidia/Nemotron-3.5-Super-VL` |
| Where it runs | [Nebius Token Factory](https://api.tokenfactory.nebius.com/v1), called directly from the backend. No router in between |
| What it does | Looks at the video, names actions with their times, compares them with the instructions, and drafts the question and one sentence |
| What it does not do | Decide what is necessary, or change the guide. The author does that |
| Without it | No questions can be found. There is no other model to fall back on. Only the saved example, answers already given and finished guides keep working |

`text_only` uses the same model without the video. It shows how much the video adds, not how the product works without Nemotron.

Every call is stored with its model, time, tokens, cost, waiting time and reason for failure. Before a call the
program adds the highest possible cost, and does not send it if the total could pass `COST_LIMIT_USD`.

## Run it

You need [Git](https://git-scm.com/), [uv](https://docs.astral.sh/uv/getting-started/installation/)
(installs Python 3.12 if you do not have it) and [Node.js](https://nodejs.org/) 24.
You do not need to install ffmpeg: a copy comes with the Python packages.

On Windows, clone into a short path such as `C:\dev`. The build and ffmpeg fail when file paths go over 260 characters.

```
git clone https://github.com/zciop/what-experts-skip.git
cd what-experts-skip/frontend
npm ci
npm run build
cd ../backend
uv run --locked uvicorn app.main:app --port 8000
```

Open <http://localhost:8000>. The page starts in English and can be switched to Korean.

Without a key, everything runs with made-up answers marked MOCK. For real answers, copy `.env.example` to `.env`
in the main folder and add your Token Factory key. Git ignores `.env`. The key stays on the server and never reaches the browser.

To change the code with live reload, run `npm run dev` in `frontend` and open <http://localhost:5173>.

### With Docker

```
docker build -t what-experts-skip .
docker run -p 8000:8000 -v what-experts-skip:/data what-experts-skip
```

Give the key with `-e NEBIUS_API_KEY`. Settings for a public server are in [docs/hosting.md](docs/hosting.md).

## Run the tests

Each block starts in the main folder.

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
npm run test:e2e
```

The last command needs Chrome. It goes from the example and from a new task to a finished guide and a test
with beginners, at desktop and phone size. No test calls the real model.

## Measure it yourself

Run these from the main folder. Without a key and videos they do a MOCK run, which only proves that the parts are connected.

| Question | Command |
|---|---|
| Can the model see the action in three videos? | `uv run --project evals python -m evals.pilot`, then add `review` to judge |
| What do the three methods answer? | `uv run --project evals python -m evals.compare` |
| Which method passes the fixed marks? | `uv run --project evals python -m evals.bench mock`, then [docs/evaluation.md](docs/evaluation.md) |

For real runs, create `data/pilot/`, copy `evals/pilot/cases.example.json` there as `cases.json`, edit it, and add three
MP4 files of up to two minutes. They are sent to Token Factory, so use only videos you may send.
The video is sent as it is first. If the API refuses or ignores it, still images with time labels are sent instead, and the result says so.

The test with beginners starts from a finished guide in the app. Its page gives one link for each person.

## Parts

| Folder | Contents |
|---|---|
| `backend/app/` | Python, FastAPI, SQLite. `nebius.py` makes the calls, `ledger.py` guards the cost, `engine/` finds the questions |
| `frontend/` | React, TypeScript, Vite |
| `evals/` | The technical test. Mock results are never counted |
| `example/` | The saved example on the start page |
| `docs/` | [Decisions](docs/decisions.en.md), [evaluation](docs/evaluation.md), [hosting](docs/hosting.md) |

## Limits

- Nothing about detection quality or help for beginners is measured yet.
- An action that is hidden, too fast or outside the picture cannot be found. Neither can one the video never shows.
- One video shows one person's way. A habit can look like a step, which is why the author decides.
- Video limits for this model on Token Factory are not documented and have not been tested yet.
- The technical test uses cooking clips. The result may not hold for other tasks.
- There are no accounts. Whoever has the author link can edit and delete that task.
- Do not use it where a mistake can hurt someone.

## Sources and licenses

The code is under the [MIT license](LICENSE).

| Used | License | In this repository? |
|---|---|---|
| FastAPI, pydantic-settings, React, Vite | MIT | No, installed |
| Uvicorn, httpx2 | BSD-3-Clause | No, installed |
| imageio-ffmpeg | BSD-2-Clause. The ffmpeg program it installs has its own license (GPL) | No, installed |
| CaptainCook4D annotations and clips, for the technical test | Apache-2.0, according to its project page | No |
| The example on the start page | Made for this project. Its picture is drawn by ffmpeg | Yes |
