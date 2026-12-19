# Hound Pack

Python 3.10+ scripts for isolated Hound development containers, each with a Rex
window containing Pi and a shell. Requires local Docker, Git, Rex, Pi and GitHub CLI (`gh`).

```sh
./pack doctor
./pack image build
./pack image verify
./pack login
./pack new
./pack new fix-search --config /absolute/path/to/config.json
```

Without a name, `new` chooses a random adjective-noun pair such as `clever-otter`,
inspired by [buildname](https://github.com/kellegous/buildname). Active and archived
names are excluded. You can still supply an explicit name and use `--config` or
`--ref` with either form. The selected name is printed before creation begins.

`new` automatically switches the Rex app to the new agent. Pass `--stay` to keep
your current session selected: `./pack new --stay`. If multiple Rex apps are
connected, use `--client CLIENT` (find IDs with `rex client ls`) or set
`REX_CLIENT`. Switching requires Remote Control to be enabled in the Rex app;
if switching fails, the new agent remains available and the command explains why.
Automatic selection counts only connected app clients; CLI, unnamed background
connections and disconnected apps are ignored.
After creating the two blocks, Pack runs a Rex server command to balance them
to equal widths. The command targets the new session and block IDs explicitly,
so balancing also works with `--stay` and does not affect your current window.

Edit `pack.json` to change the source repository URL, default Hound config, image,
or starting port. The default Hound config is the public `default.config.json`
beside `pack.json`. Relative configured paths resolve from this directory;
an explicit `--config PATH` resolves from your current directory.
Each agent gets a dedicated Rex session named `hound-NAME`,
containing its Pi and shell window. The pack saves that session's explicit ID
in the agent's state. The old global `rex_session` config field is ignored.
`open NAME` renames an existing agent's Rex session if it is not shared with other
agents. For a legacy shared session, stop and start each agent to give it a
dedicated session. Unrelated windows remain in place.
If you delete an agent's Rex session, the pack detects the stale ID and creates
a replacement automatically. `open NAME` also recovers a partial session whose
container was created but whose Rex window could not be opened. Connection and
permission errors are reported without creating duplicate Rex sessions.
Rex creates the session on its server; select it in the Rex app to view its windows.

The local Hound `config.json`, `.env` files and `.pack/` are ignored by Git;
keep repository credentials and other private configuration in those local files.

Run `./pack login` on your laptop and complete both Codex and GitHub
authentication in your browser. The command first runs your installed Pi's
`auth login openai-codex`, using a
pack-specific profile at `.pack/auth/`. Its localhost callback runs on the
laptop, so no authentication ports need to be published from containers. A failed
or cancelled Codex login returns Pi's failure status without starting GitHub
login. The command does not need Docker.

Next, the command runs the laptop's `gh auth login --web --git-protocol https
--insecure-storage --hostname github.com`. GitHub credentials are stored in
`.pack/auth/gh/`, rather than the Mac's Keychain, so containers can use them.
The directory is private (mode 700), with configuration files restricted to mode
600. GitHub's optional Git setup is directed to a pack-specific Git config,
preserving the laptop's normal Git configuration. If GitHub login fails, the
command returns its failure status and retains the completed Codex login.
Use `./pack login --github-only` to sign in to GitHub separately. Running agents
with the shared authentication mount can use those credentials immediately.

The development image includes GitHub CLI 2.108.0, sets
`GH_CONFIG_DIR=/pack-auth/gh`, and configures Git to use `gh` as the HTTPS
credential helper for GitHub. Rebuild with `./pack image build` before creating
new agents. All new agents use the shared GitHub login, including for private
repository fetches and pushes. Check it with
`./pack exec NAME -- gh auth status`. Existing containers retain their original
image and must be recreated to gain the installed CLI and environment settings;
restarting them or running `migrate-auth` does not upgrade their image.

Agents also include [github/gh-stack](https://github.com/github/gh-stack), pinned
to v0.3.0, for stacked pull requests. Run `gs --help` or `gh stack --help` in an agent to see its
commands. It uses the shared GitHub login from `./pack login`. Rebuild the image
and create new agents to get the extension; existing containers keep their old
image. Both the image build and `./pack image verify` check that `gh stack` and `gs` run.

All new agents share that writable credential directory, including Pi's token
refresh lock files. Each session's `pi/auth.json` links to the common store inside
the container; settings and conversations remain separate in its own `pi/`
directory. The shared directory has mode 700 and its credential file has mode 600.
Credentials are ignored by Git and are never included in the image. Logging out
from an agent removes the shared login for all agents. All agents use your
account's shared allowance. Run `./pack login` again if reauthentication is needed.

For sessions created before shared login was added:

```sh
./pack stop sunny-fox
./pack migrate-auth sunny-fox
./pack start sunny-fox
```

Migration recreates the stopped container with the shared mount and its original
image. Source, config, indexes, conversations and settings remain in place. Any old
per-session auth file is retained as `pi/auth.before-shared.json`. The old stopped
container is retained as `hound-pack-NAME-pre-shared-auth`, preserving files in
its writable layer (for example, tools installed manually). Those files are not
copied into the new container. Remove the backup with `docker rm` when no longer
needed; normal pack removal leaves that backup alone. Migration is unnecessary
for newly created sessions and does not require rebuilding the image.

In the shell block, run `hound-run`. It builds Hound, then runs it from the
session's runtime directory with its config snapshot. The first session publishes
container port 6080 at http://localhost:6090; later sessions use the next available
port. Hound must listen on all container interfaces. Indexing may delay readiness.
The server stays in the shell foreground; stop it with Ctrl-C.

The source directory contains `config.json` as a relative symlink to
`../runtime/config.json`. It works both on your laptop and inside the container;
editing either path changes the same session configuration. The symlink is
excluded from Git locally, and Pack never replaces an existing file or a
different symlink. `open NAME` and `start NAME` add the link to older sessions
when it is missing. Use `hound-run` to keep index data in the runtime directory.

```sh
./pack list
./pack exec fix-search -- make validate
./pack stop fix-search
./pack start fix-search
./pack open fix-search
./pack zed fix-search
./pack remove fix-search
./pack remove another-session --purge
```

`zed NAME` opens that agent's source directory in Zed on your laptop. It requires
the `zed` CLI on your PATH and works even when the container is stopped.

`stop` closes the session's Rex window and stops its container. Removing or
stopping the last agent closes the Rex session too, provided it has no unrelated
windows, and clears its saved target so a future start creates a fresh session.
Other agents and unrelated windows are retained. `start` restarts
the container and creates the two blocks again. Closing a window manually leaves
the container running; `open` recreates the window. An existing window is retained.
If you manually close only one block or exit Pi, close that window and run `open`
to restore the pair. Hound itself must be restarted with `hound-run` after stopping.

`remove` removes the container/window and archives the source, conversations and
other session files under `.pack/archive/NAME`. `--purge` permanently deletes
those session files instead. Neither operation deletes the shared login.
Partial creation failures retain their files and state for inspection/removal.
Do not reuse an archived name until you move or remove its old archive.

Each new session gets a fresh clone directly from
`https://github.com/hound-search/hound.git` and its own `pack/NAME` branch,
starting at the remote default branch's current HEAD. Pack does not use the
local Hound checkout or a cached clone. Use `new NAME --ref BRANCH_OR_TAG_OR_COMMIT`
to start from another remote revision, for example `./pack new --ref main`.
The repository URL is configured by `source` in `pack.json`; existing agents
keep their current checkouts. New agent state records the repository and starting
commit. Creation requires network access; public HTTPS cloning needs no login.
Pack copies the host Git `user.name` and `user.email` settings, as resolved
from the Pack directory, into each new checkout's local Git configuration.
When starting from a remote branch (including the default HEAD), `pack/NAME`
tracks that branch, so `git pull` works from the agent branch. Starting from a
tag, commit or separately fetched ref leaves upstream tracking unset.
For an older agent based on main, set tracking once with
`git branch --set-upstream-to=origin/main`, then run `git pull`.
Session clones explicitly use Git's `files` reference format, overriding a host
default of `reftable` so the container's Debian Git can read them. If an older
session reports an unsupported `refstorage` extension, convert it using your
laptop's newer Git (without deleting or recloning its working copy):

```sh
./pack stop emerald-pine
./pack repair-git emerald-pine
./pack start emerald-pine
```

Keep other Git processes out of that checkout during conversion. The repair
preserves commits, branches, staged changes and working-tree changes; shared
authentication and other session files are unaffected. No image rebuild is needed.

Authentication for private Git repositories must be configured separately inside
the container; host SSH keys and the Docker socket are not mounted.

Config is copied once, without modifying its contents. Relative database paths
resolve under `/session/runtime`. Config entries referencing host paths need to be
adapted to container paths; arbitrary host mounts are not currently supported.
Source, dependencies and indexes are private to each session; credentials are shared.
Rebuilding the image affects new containers; existing containers retain their old
image until removed and recreated. Image verification builds a fresh clone and
runs `make validate`; it requires network access for dependencies.

Toolchain: Go 1.27.1, Node 26, Pi 1.10.0, GitHub CLI 2.108.0, gh-stack 0.3.0,
fd, ripgrep (`rg`), jq, Vim, C/C++ tools, Make, Git and additional
VCS clients. The image build matches the development user's UID/GID to your host
account so it can access private bind-mounted files. Build it using this CLI on
the machine where it will run. Node and Debian base tags receive upstream updates; this is a local
development image, not a fully digest-pinned reproducible release.

The image provides `fd` using Debian's `fd-find` package and an `fd` symlink, plus
`rg` from the `ripgrep` package, so Pi can use both tools without installing them.

Run orchestration tests with `python3 -m unittest discover -s tests -v`.

The image restores Go's PATH and `~/.local/bin` in `/etc/profile.d/hound-toolchain.sh` for login
shells. In a container created with an older image, fix the current shell with
`export PATH="$HOME/.local/bin:/usr/local/go/bin:/home/developer/go/bin:$PATH"`. Rebuild the image
for future sessions; existing containers continue using their original image.
