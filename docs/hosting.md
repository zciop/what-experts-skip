# Run it on a public server

One container and one disk are enough. Do not start more than one copy: searches run inside the program, and SQLite is a file.

| What the server needs | Value |
|---|---|
| Image | the `Dockerfile` in the main folder |
| Memory | 2 GB. Converting one two-minute 1080p video reached 0.85 GB in a test on 2026-12-28, and two can run at once |
| Disk | 10 GB, mounted at `/data` |
| Port | `PORT`, or 8000 |
| Health check | `/api/status` |
| Address | HTTPS, so that videos, photos and private links are not sent in the open |

## Settings

Set these in the host's own settings page. Never put the key in the image or in the repository.

| Setting | Suggested | What it does |
|---|---|---|
| `NEBIUS_API_KEY` | your key | Without it, only MOCK answers |
| `COST_LIMIT_USD` | what you can spend in total | Nothing is sent once the total could pass this |
| `LIVE_RUNS_PER_DAY` | 20 | Searches in any 24 hours, for all visitors together |
| `MAX_UPLOAD_MB` | 200 | Larger files are refused |
| `TASK_DAYS` | 30 | Older tasks are deleted, except those with a test of beginners |

The database remembers the spending. If the disk is lost, the counting starts again at zero, so also set a limit in the Nebius account if it offers one.

When a limit is reached or the model is down, visitors can still use the saved example, answer questions they already have and read guides.

## After each deployment

1. Open the page in a private window. The example must show without a login.
2. Answer the example and make a guide. Open it on a phone.
3. Send one short video. The page must say "Live result".
4. Restart the server. The task must still be there.
5. Search the page's source and network traffic for the key. It must not be there.

## Save a real example

Finish one search with a video that may be published, then run this in `backend` with the last part of the task's address:

```
uv run --locked python -m app.example <task id> --i-may-publish-this-video
```

It writes `example/`. Watch the video again before you commit it: no faces, papers, brands or voices.
Git ignores all videos, so this one also needs the line `!example/video.mp4` at the end of `.gitignore`.
