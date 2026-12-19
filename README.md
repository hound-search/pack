# Hound factory

Python 3.10+ scripts for isolated Hound development containers, each with a Rex
window containing Pi and a shell. Requires local Docker, Git, Rex, Pi and GitHub CLI (`gh`).

```sh
./factory doctor
./factory image build
./factory image verify
./factory login
./factory new
./factory new fix-search --config /absolute/path/to/config.json
```

Without a name, `new` chooses a random adjective-noun pair such as `clever-otter`,
inspired by [buildname](https://github.com/kellegous/buildname). Active and archived
names are excluded. You can still supply an explicit name and use `--config` or
`--ref` with either form. The selected name is printed before creation begins.

Edit `factory.json` to change the source checkout, default Hound config, image,
or starting port. Each agent gets a dedicated Rex session named `hound-NAME`,
containing its Pi and shell window. The factory saves that session's explicit ID
in the agent's state. The old global `rex_session` config field is ignored.
`open NAME` renames an existing agent's Rex session if it is not shared with other
agents. For a legacy shared session, stop and start each agent to give it a
dedicated session. Unrelated windows remain in place.
If you delete an agent's Rex session, the factory detects the stale ID and creates
a replacement automatically. `open NAME` also recovers a partial session whose
container was created but whose Rex window could not be opened. Connection and
permission errors are reported without creating duplicate Rex sessions.
Rex creates the session on its server; select it in the Rex app to view its windows.

The local Hound `config.json`, `.env` files and `.factory/` are ignored by Git;
keep repository credentials and other private configuration in those local files.

Run `./factory login` on your laptop and complete both Codex and GitHub
authentication in your browser. The command first runs your installed Pi's
`auth login openai-codex`, using a
factory-specific profile at `.factory/auth/`. Its localhost callback runs on the
laptop, so no authentication ports need to be published from containers. A failed
or cancelled Codex login returns Pi's failure status without starting GitHub
login. The command does not need Docker.

Next, the command runs the laptop's `gh auth login --web --git-protocol https
--insecure-storage --hostname github.com`. GitHub credentials are stored in
`.factory/auth/gh/`, rather than the Mac's Keychain, so containers can use them.
The directory is private (mode 700), with configuration files restricted to mode
600. GitHub's optional Git setup is directed to a factory-specific Git config,
preserving the laptop's normal Git configuration. If GitHub login fails, the
command returns its failure status and retains the completed Codex login.

The development image includes GitHub CLI 2.108.0, sets
`GH_CONFIG_DIR=/factory-auth/gh`, and configures Git to use `gh` as the HTTPS
credential helper for GitHub. Rebuild with `./factory image build` before creating
new agents. All new agents use the shared GitHub login, including for private
repository fetches and pushes. Check it with
`./factory exec NAME -- gh auth status`. Existing containers retain their original
image and must be recreated to gain the installed CLI and environment settings;
restarting them or running `migrate-auth` does not upgrade their image.

All new agents share that writable credential directory, including Pi's token
refresh lock files. Each session's `pi/auth.json` links to the common store inside
the container; settings and conversations remain separate in its own `pi/`
directory. The shared directory has mode 700 and its credential file has mode 600.
Credentials are ignored by Git and are never included in the image. Logging out
from an agent removes the shared login for all agents. All agents use your
account's shared allowance. Run `./factory login` again if reauthentication is needed.

For sessions created before shared login was added:

```sh
./factory stop sunny-fox
./factory migrate-auth sunny-fox
./factory start sunny-fox
```

Migration recreates the stopped container with the shared mount and its original
image. Source, config, indexes, conversations and settings remain in place. Any old
per-session auth file is retained as `pi/auth.before-shared.json`. The old stopped
container is retained as `hound-factory-NAME-pre-shared-auth`, preserving files in
its writable layer (for example, tools installed manually). Those files are not
copied into the new container. Remove the backup with `docker rm` when no longer
needed; normal factory removal leaves that backup alone. Migration is unnecessary
for newly created sessions and does not require rebuilding the image.

In the shell block, run `hound-run`. It builds Hound, then runs it from the
session's runtime directory with its config snapshot. The first session publishes
container port 6080 at http://localhost:6090; later sessions use the next available
port. Hound must listen on all container interfaces. Indexing may delay readiness.
The server stays in the shell foreground; stop it with Ctrl-C.

```sh
./factory list
./factory exec fix-search -- make validate
./factory stop fix-search
./factory start fix-search
./factory open fix-search
./factory zed fix-search
./factory remove fix-search
./factory remove another-session --purge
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
other session files under `.factory/archive/NAME`. `--purge` permanently deletes
those session files instead. Neither operation deletes the shared login.
Partial creation failures retain their files and state for inspection/removal.
Do not reuse an archived name until you move or remove its old archive.

Each session has an independent clone and `factory/NAME` branch, starting at the
local source checkout's committed HEAD (override with `new NAME --ref REVISION`).
Uncommitted host changes are not copied. The remote points at Hound on GitHub.
Session clones explicitly use Git's `files` reference format, overriding a host
default of `reftable` so the container's Debian Git can read them. If an older
session reports an unsupported `refstorage` extension, convert it using your
laptop's newer Git (without deleting or recloning its working copy):

```sh
./factory stop emerald-pine
./factory repair-git emerald-pine
./factory start emerald-pine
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

Toolchain: Go 1.27.1, Node 26, Pi 1.10.0, GitHub CLI 2.108.0, C/C++ tools, Make, Git and additional
VCS clients. The image build matches the development user's UID/GID to your host
account so it can access private bind-mounted files. Build it using this CLI on
the machine where it will run. Node and Debian base tags receive upstream updates; this is a local
development image, not a fully digest-pinned reproducible release.

Run orchestration tests with `python3 -m unittest discover -s tests -v`.

The image restores Go's PATH in `/etc/profile.d/hound-toolchain.sh` for login
shells. In a container created with an older image, fix the current shell with
`export PATH="/usr/local/go/bin:/home/developer/go/bin:$PATH"`. Rebuild the image
for future sessions; existing containers continue using their original image.
