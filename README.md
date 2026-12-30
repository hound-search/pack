# Hound Pack

![Four happy hounds together in a sunny meadow](imgs/hound-pack.png)

Hound Pack makes it easy to work on multiple changes to [Hound](https://github.com/hound-search/hound) at the same time, using a separate AI coding agent and development environment for each change.

Each agent runs independently with the following resources.

- Fresh Hound checkout and Git branch (`pack/NAME`).
- Docker container with the tools needed to build and test Hound.
- Rex session with Pi in one pane and an interactive shell in the other.
- Hound configuration, search indexes, conversation history and local web port.

Sign in to Codex and GitHub once to give all your agents access to both accounts. You can run agents in parallel, inspect their changes locally and stop them when you are done.

## Requirements

Install these tools on the machine where you plan to run Pack and its containers. Each command should be available on your `PATH`.

| Tool | Purpose |
| --- | --- |
| Python 3.10+ | Runs the `pack` CLI using the standard library. |
| Git | Clones Hound and creates branches. Must support `git clone --ref-format=files`. |
| Docker | Builds and runs the development containers. Start the local Docker engine before using Pack. |
| Rex | Provides the terminal sessions. You'll need a running Rex server, the `rex` CLI and the Rex app. |
| Pi (`pi`) | Signs in to Codex on your machine. |
| GitHub CLI (`gh`) | Signs in to GitHub on your machine. |

You'll also need a Codex account, a GitHub account, a browser for signing in and network access for downloading images, dependencies and source code.

Go, Node.js, Make and the other development tools are included in the Docker image.

## Getting started

Run the following steps on your machine, outside the containers.

### 1. Clone Pack and check your environment

```sh
git clone https://github.com/hound-search/pack.git hound-pack
cd hound-pack
./pack doctor
```

`doctor` checks that the required commands and configuration file are present and that Docker is running.

Configure Git with your name and email if you have not already done so. Pack copies these settings into each new checkout.

Open the Rex app and enable Remote Control if you want Pack to automatically switch to each new agent's session.

### 2. Sign in to Codex and GitHub

```sh
./pack login
```

Complete the two browser logins when prompted, starting with Codex. Pack saves the credentials locally and shares them with all its agents. You only need to repeat this step when reauthentication is needed.

To sign in to GitHub again on its own, run `./pack login --github-only`.

### 3. Build the development image

```sh
./pack image build
```

This builds the Docker image for your machine with Hound's development tools and your user's UID and GID, so agents can access their files on your machine.

To rebuild the image without using Docker's build cache, run `./pack image build --force`.

Optionally, verify the image by building a fresh Hound checkout and running its validation suite.

```sh
./pack image verify
```

### 4. Choose a Hound configuration (optional)

Pack ships with [default.config.json](default.config.json), which indexes a handful of public repositories. You can use it to get started immediately.

To use your own Hound configuration, create a `config.json` alongside `pack.json` and create your agent with `--config config.json`. Pack copies the configuration into each new agent's runtime directory. Paths in the configuration must work inside the container, and Hound must listen on all container interfaces (port 6080).

### 5. Create your first agent

```sh
./pack new
```

Pack chooses a random name such as `clever-otter`, clones the latest Hound source, creates a branch and starts the container. It creates a Rex session named `hound-clever-otter` with Pi and a shell side by side, then attempts to switch the Rex app to it.

Alternatively, create an agent with a specific name or custom configuration.

```sh
./pack new fix-search --config config.json
```

Pi is ready to take a coding task. Use the shell pane to inspect the code, run tests or start Hound.

### 6. Run Hound

Run this command in the agent's shell pane in Rex.

```sh
hound-run
```

This builds Hound and starts the server using the agent's configuration. Open the URL printed by `pack new` in your browser. Port allocation starts at [http://localhost:6090](http://localhost:6090), and each agent gets the next available port.

Allow time for the initial indexing to complete. Press Ctrl-C in the shell to stop Hound.

New agents have Chrome DevTools MCP configured in Pi. After starting Hound, ask Pi to open `http://127.0.0.1:6080` and inspect the console or take a screenshot. Use `/mcp` in Pi to inspect the server's status.

Chromium runs headlessly with a temporary profile. Docker blocks the nested namespaces Chromium's sandbox needs, so the browser runs with `--no-sandbox` inside the existing agent container. Use it with trusted development pages.

If you already built the image before this feature was added, run `./pack image build` before creating an agent. Existing containers keep their original image.

## Working with agents

Use the agent's name to manage it from your machine. Run `./pack list` to find the names, container status and local web ports of your agents.

| Command | What it does |
| --- | --- |
| `./pack new fix-search` | Create another agent. |
| `./pack list` | List existing agents. |
| `./pack exec fix-search -- make validate` | Run validation inside a running agent. |
| `./pack exec -t fix-search -- bash -l` | Open an interactive shell with a TTY (`--tty` also works). |
| `./pack zed fix-search` | Open its source in your local Zed editor (requires the `zed` CLI). |
| `./pack stop fix-search` | Stop the container and close its Rex window, keeping its files. |
| `./pack start fix-search` | Restart the container and reopen its Rex window. |
| `./pack open fix-search` | Reopen or recover a Rex window and start the container if needed. |
| `./pack remove fix-search` | Remove the agent and archive its files under `.pack/archive/fix-search`. |
| `./pack remove fix-search --purge` | Remove the agent and permanently delete its session files. |

After restarting an agent, run `hound-run` again if you want to use its web interface. Both removal commands preserve your shared login.

For all available commands and options, run `./pack --help` or `./pack COMMAND --help`.

### Creating agents from another revision

By default, new branches start from the remote's current default branch and track it. Use `--ref` to start from a particular branch, tag or commit.

```sh
./pack new fix-search --ref main
```

You can also omit the name to generate one automatically. Use `--stay` to create an agent without switching away from your current Rex session. If several Rex apps are connected, use `rex client ls` to find a client ID and pass it to `--client`, or set `REX_CLIENT`.

## Configuration and files

Edit [pack.json](pack.json) to change defaults for future agents.

| Setting | Default | Purpose |
| --- | --- | --- |
| `source` | `https://github.com/hound-search/hound.git` | Repository to clone. |
| `config` | `default.config.json` | Hound configuration to copy into each agent. |
| `image` | `hound-pack:dev` | Docker image to build and use. |
| `first_port` | `6090` | First local web port to try. |

Relative `config` paths in `pack.json` are resolved from the Pack directory. Paths passed to `--config` are resolved from your current directory. Existing agents keep their own configuration and checkout.

Pack stores its local files in `.pack/` beside the `pack` CLI.

| Path | Contents |
| --- | --- |
| `.pack/sessions/NAME/source/` | The agent's Git checkout. |
| `.pack/sessions/NAME/runtime/` | Hound configuration and runtime data, including relative index paths. |
| `.pack/sessions/NAME/pi/` | The agent's Pi settings and conversations. |
| `.pack/metadata/NAME/session.json` | Host-managed session metadata, mounted read-only at `/session/metadata/session.json`. |
| `.pack/archive/` | Files from removed agents. |
| `.pack/auth/` | Shared Codex and GitHub credentials. |

The agent's `source/config.json` is a symlink to its runtime configuration, so you can edit it from your machine or the container. Inside the container, the session directory is mounted at `/session`. Arbitrary host paths are not mounted.

Agents can read their host web port with `jq .port /session/metadata/session.json`. Pack updates this metadata on the host.

All agents share the same Codex allowance and GitHub login. Logging out from one agent logs out all of them. Pack stores GitHub credentials in private local files so containers can access them. Keep sensitive configuration in the Git-ignored `config.json`, `.env` files or `.pack/` directory.

## Troubleshooting

- **Rex did not switch to the new agent.** Select `hound-NAME` manually in the Rex app or enable Remote Control. If the window is missing, run `./pack open NAME`. If only one pane is missing, close the window and then run `open` to restore both panes.
- **GitHub authentication is failing.** Run `./pack login --github-only` and check it inside an agent with `./pack exec NAME -- gh auth status`. Pack clones source on your machine, so private source repositories also require host Git authentication. Host SSH keys are not mounted into containers.
- **Image tools are outdated.** Run `./pack image build` again and create a new agent. Existing containers retain the image they were created with.
- **Agent creation failed partway through.** Use `./pack list` and inspect the retained files in `.pack/sessions/NAME/`. Try `./pack open NAME` if its container exists, or remove the partial agent before creating another one.

## Developing Pack

The [Dockerfile](Dockerfile) defines the container toolchain, including Go, Node, Pi, GitHub CLI and [gh-stack](https://github.com/github/gh-stack). Use `gs --help` or `gh stack --help` inside an agent to get started with stacked pull requests.

Use the following command to run Pack's orchestration tests.

```sh
python3 -m unittest discover -s tests -v
```
