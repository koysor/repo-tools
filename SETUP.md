# Setting up or updating a machine

This guide takes a new Windows or Linux machine to the point where every repo of [github.com/koysor](https://github.com/koysor) that you can access is cloned, every `.venv` is built, every check passes, and you can commit and push without typing a password.

It is written for an agent such as Claude Code to follow step by step, with a person on hand for the few steps that need one. Every step says how to tell it is already done, so the guide can be re-run safely on a machine that is half set up, or used to [update one that is already set up](#updating-a-machine-that-is-already-set-up).

## At a glance

| | |
|---|---|
| **End state** | git, GitHub CLI, uv, Python 3.14, Claude Code, VS Code, T3 Code, the Google Antigravity app (2.x), the Google Antigravity CLI (`agy`), GitHub Copilot (CLI and VS Code), AWS CLI (v2), GitHub Desktop (Windows), GitKraken (Linux) and the Claude desktop app (Windows; Linux is beta) installed; signed in to GitHub with an SSH key; every repo cloned side by side in one folder; every `.venv` built; lint, format, type checks and tests green |
| **Time** | About 20–30 minutes, most of it downloads |
| **What the person does** | Signs in to GitHub and Claude Code in the browser, answers two questions (passphrase, git identity), and approves any installer prompts |
| **Which repos** | All of the owner's repos the signed-in GitHub account can see. With access to private repos they are cloned too; without it, only the public ones. Nothing in this guide changes between the two |
| **Golden rule** | Never copy a `.venv` folder from another machine. It holds platform-specific executables; `uv sync` rebuilds it in seconds |

**For the agent.** Work through the steps in order. After each one, run its **Check** and do not move on until it passes. When a step says **Ask the person**, stop and ask. Commands that open a browser or ask questions in the terminal (`gh auth login`, `claude`) cannot be answered through a non-interactive shell: ask the person to run them, in Claude Code by typing `!` followed by the command. Finish with the summary in [step 11](#11-final-check).

Commands are given for **Windows** (PowerShell) and **Linux** (bash, with `apt` for Debian and Ubuntu; use the equivalent package manager elsewhere). A command not marked for either system runs unchanged in both.

- **Windows:** run the commands marked Windows in PowerShell, even after Claude Code has switched to Git Bash (step 2).
- **Linux:** `sudo` may ask for a password, which an agent's shell cannot answer. If it does, ask the person to run those commands in their own terminal.

## How to start

The person installs Claude Code first (step 2 has the one-line installer), opens it in any folder, and says:

> Set up this machine by following https://github.com/koysor/repo-tools/blob/main/SETUP.md

To bring an existing machine up to date, they say instead:

> Update this machine by following https://github.com/koysor/repo-tools/blob/main/SETUP.md

## Updating a machine that is already set up

Run these in order, from the repos folder.

1. **Upgrade the tools.**

   Windows (`winget upgrade` exits with an error code when there is nothing to upgrade, which is fine):

   ```powershell
   winget upgrade --id Git.Git -e
   winget upgrade --id GitHub.cli -e
   winget upgrade --id astral-sh.uv -e
   winget upgrade --id Microsoft.VisualStudioCode -e
   winget upgrade --id Anthropic.Claude -e
   winget upgrade --id Amazon.AWSCLI -e
   winget upgrade --id Docker.DockerDesktop -e   # only if Docker is installed
   claude update          # if installed with winget: winget upgrade --id Anthropic.ClaudeCode -e
   agy update             # Google Antigravity CLI
   copilot update         # GitHub Copilot CLI
   ```

   Linux:

   ```bash
   sudo apt update && sudo apt install --only-upgrade -y git gh code antigravity-app claude-desktop
   sudo apt install --only-upgrade -y docker.io docker-buildx docker-compose-v2   # only if Docker is installed (Ubuntu packages)
   uv self update
   claude update
   agy update             # Google Antigravity CLI
   copilot update         # GitHub Copilot CLI
   # AWS CLI: download the zip again (see step 2) and run: sudo /tmp/aws/install --update
   ```

   Both:

   ```bash
   uv python upgrade 3.14
   ```

   The Antigravity app's version (2.x, for example 2.43.1) and the CLI's (1.x, for example 1.6.4) are numbered separately. Check the CLI with `agy --version` and the app with `dpkg -s antigravity-app` on Linux. On Windows, the app is updated from its own download page (see step 2); `agy update` covers only the CLI.

   T3 Code updates itself on Debian and Ubuntu; on Windows use `winget upgrade --id T3Tools.T3Code -e`. **If the agent is running inside T3 Code or VS Code, ask the person to upgrade that app after the other steps**, because upgrading it can end the session.

2. **Sync the repos.** First see what is behind:

   ```bash
   uv run --project repo-tools sync-repos --check --root .
   ```

   Then run `.\repo-tools\sync-check.cmd -Yes` (Windows) or `repo-tools/sync-check.sh --yes` (Linux). It rebases local commits onto incoming ones without asking, so **ask the person** first if any repo has local work.
3. **Re-read this guide**, which the sync may have changed. Then work through the **Check** of steps 2 to 10, carrying out only the steps whose check fails: this picks up new tools, new repos and new per-repo setup.
4. Finish with [step 11](#11-final-check).

## 1. Before leaving the old machine (optional)

Skip this on a first machine. Otherwise, on the old machine, from the repos folder:

1. **Make sure everything is pushed.** `uv run --project repo-tools repo-status --fetch --root .` must report every repo as clean, with no unpushed commits and no stashes. Commit and push, or deliberately drop, anything it lists.
2. **Find local-only files.** In each repo, `git status --ignored --short` lists ignored files. Most are rebuildable (`.venv`, caches); copy anything that is not, such as a `.env` file or local data.
3. **Copy the files no git repo holds:**
   - `CLAUDE.private.md` in the repos folder, if it exists: guidance about private repos that `install-workspace` appends to the repos folder's `CLAUDE.md`.
   - Claude Code's memory for the repos folder: `~/.claude/projects/<folder named after the repos path>/memory/`. On the new machine it goes in the folder named after the new path (for example `C--Repos` for `C:\Repos`, `-home-<user>-repos` for `~/repos`), which appears once Claude Code has been opened there.

## 2. Install the core tools

**Sign in to Copilot** once the CLI is installed: **ask the person to run** `copilot login` (it opens a browser), and to sign in to Copilot in VS Code (Accounts menu or the Copilot icon). Both need the GitHub account that has a Copilot seat.

**Sign in to AWS** only if the person uses AWS: **ask them to run** `aws login` (it opens a browser). The CLI does not need signing in for this repo setup, so skip this if they don't use AWS.

**Check first:** `git --version` (2.21 or newer), `gh --version`, `uv --version`, `claude --version`, `code --version`, and whether T3 Code opens. Install only what is missing. On a machine with no desktop, skip VS Code and T3 Code.

### Windows

```powershell
winget install --id Git.Git -e --source winget          # Git for Windows: git, Git Bash, OpenSSH
winget install --id GitHub.cli -e --source winget       # gh
winget install --id astral-sh.uv -e --source winget     # uv
irm https://claude.ai/install.ps1 | iex                 # Claude Code (or: winget install Anthropic.ClaudeCode)
winget install --id Microsoft.VisualStudioCode -e --source winget   # VS Code
winget install --id T3Tools.T3Code -e --source winget   # T3 Code desktop app
winget install --id Anthropic.Claude -e --source winget # Claude desktop app (x64 and ARM64; from Anthropic's installer)
winget install --id Amazon.AWSCLI -e --source winget    # AWS CLI v2
irm https://antigravity.google/cli/install.ps1 | iex    # Google Antigravity CLI (agy), into %LOCALAPPDATA%\agy\bin
winget install GitHub.Copilot -e --source winget        # GitHub Copilot CLI (copilot)
```

**Google Antigravity app (2.x).** Download the x64 installer, `Antigravity-x64.exe`, from [antigravity.google/download?os=windows](https://antigravity.google/download?os=windows), run it, and accept the defaults. (Google's Windows download page has no winget package, so this step is manual. Use the ARM64 installer on ARM machines.)

**GitHub Desktop.** On Windows, download the installer from [desktop.github.com](https://desktop.github.com/) and run it. Sign in with the GitHub account from step 4 when it first opens.

winget does not update the `PATH` of terminals that are already open. Reload it in the current PowerShell:

```powershell
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
```

**Restart Claude Code after installing Git for Windows.** Without Git Bash, Claude Code falls back to PowerShell for its shell; with it, Claude Code uses Bash, which the repos' `.sh` scripts and guidance assume.

### Linux (Debian, Ubuntu)

```bash
sudo apt update && sudo apt install -y git curl openssh-client

# gh, from GitHub's official apt repository
(type -p wget >/dev/null || (sudo apt update && sudo apt install wget -y)) \
  && sudo mkdir -p -m 755 /etc/apt/keyrings \
  && out=$(mktemp) && wget -nv -O$out https://cli.github.com/packages/githubcli-archive-keyring.gpg \
  && cat $out | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg > /dev/null \
  && sudo chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
  && sudo mkdir -p -m 755 /etc/apt/sources.list.d \
  && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list > /dev/null \
  && sudo apt update \
  && sudo apt install gh -y

curl -LsSf https://astral.sh/uv/install.sh | sh          # uv
curl -fsSL https://claude.ai/install.sh | bash            # Claude Code

# VS Code, from Microsoft's official apt repository
sudo apt install -y wget gpg
wget -qO- https://packages.microsoft.com/keys/microsoft.asc | sudo gpg --dearmor -o /usr/share/keyrings/microsoft.gpg
printf '%s\n' 'Types: deb' 'URIs: https://packages.microsoft.com/repos/code' 'Suites: stable' 'Components: main' 'Architectures: amd64,arm64' 'Signed-By: /usr/share/keyrings/microsoft.gpg' | sudo tee /etc/apt/sources.list.d/vscode.sources > /dev/null
sudo apt update && sudo apt install -y code

# Google Antigravity app (2.x), from Google's official apt repository (x64 and ARM64; updates arrive through apt)
sudo mkdir -p /etc/apt/keyrings
curl -fsSL https://us-central1-apt.pkg.dev/doc/repo-signing-key.gpg | sudo gpg --dearmor --yes -o /etc/apt/keyrings/antigravity-repo-key.gpg
echo "deb [signed-by=/etc/apt/keyrings/antigravity-repo-key.gpg] https://us-central1-apt.pkg.dev/projects/antigravity-auto-updater-dev/ antigravity-app-debian main" | sudo tee /etc/apt/sources.list.d/antigravity-app.list > /dev/null
sudo apt update && sudo apt install -y antigravity-app

# Google Antigravity CLI (agy), into ~/.local/bin
curl -fsSL https://antigravity.google/cli/install.sh | bash

# GitHub Copilot CLI (copilot), into ~/.local/bin; checksum-verified against the GitHub release
curl -fsSL https://gh.io/copilot-install | bash
```

```bash
# AWS CLI v2, from AWS's official installer (x86_64; on ARM64 use awscli-exe-linux-aarch64.zip). Installs to /usr/local/aws-cli.
sudo apt install -y unzip
curl -fsSL -o /tmp/awscliv2.zip https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip
unzip -q /tmp/awscliv2.zip -d /tmp && sudo /tmp/aws/install
rm -rf /tmp/aws /tmp/awscliv2.zip
```

```bash
# GitKraken (official Linux .deb from GitKraken's release server), installed with apt
curl -sL -o ~/Downloads/gitkraken-amd64.deb https://api.gitkraken.dev/releases/production/linux/x64/active/gitkraken-amd64.deb
sudo apt install -y ~/Downloads/gitkraken-amd64.deb
```

GitKraken is the Git GUI for Linux. GitHub Desktop has no official Linux build, so Linux uses GitKraken instead. GitKraken does not publish a checksum for its `.deb`, so the download comes straight from the URL above. To upgrade, run the same commands again.

```bash
# Claude desktop app (beta; Debian and Ubuntu, x86_64 or arm64), from Anthropic's apt repository.
# Updates arrive through apt upgrade. Needs Ubuntu 22.04+ or Debian 12+.
sudo apt install -y curl gnupg
sudo curl -fsSLo /usr/share/keyrings/claude-desktop-archive-keyring.asc https://downloads.claude.ai/claude-desktop/key.asc
gpg --show-keys /usr/share/keyrings/claude-desktop-archive-keyring.asc   # the only fingerprint must be 31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE
echo "deb [arch=amd64,arm64 signed-by=/usr/share/keyrings/claude-desktop-archive-keyring.asc] https://downloads.claude.ai/claude-desktop/apt/stable stable main" | sudo tee /etc/apt/sources.list.d/claude-desktop.list
sudo apt update && sudo apt install -y claude-desktop
```

The app does not update itself, so `apt upgrade` is how it stays current. Its Cowork feature also needs KVM: `sudo usermod -aG kvm $USER`, then log out and back in. Cowork is optional for this setup. Non-Debian distributions are not covered by this guide.

GitHub Copilot in VS Code is built into current VS Code builds, so there is nothing to install there. Installing the marketplace copy of Copilot Chat over a newer built-in one fails with a downgrade error, which is expected.

The CLI installer does nothing if `agy` is already present, so on a machine where it was installed earlier, run `agy update` instead.

For T3 Code on Linux, download the `.deb` from [t3.codes/download](https://t3.codes/download) and run `sudo apt install ./T3-Code-*.deb` in the download folder.

uv and Claude Code install into `~/.local/bin`. If `uv` or `claude` is not found afterwards, open a new shell or run `export PATH="$HOME/.local/bin:$PATH"`.

### Python

```bash
uv python install 3.14
```

uv manages Python itself; there is no separate Python installer. A repo that pins an exact version (`==3.14.N`) gets it downloaded automatically by `uv sync`.

**Check:** `git --version` reports 2.21 or newer, and `gh --version`, `uv --version`, `uv python find 3.14`, `claude --version`, `code --version`, `agy --version`, `copilot --version`, `aws --version` and `dpkg -s gitkraken` (Linux) or the GitHub Desktop app (Windows) all succeed (`agy` reports 1.x or newer, `copilot` 1.x or newer), T3 Code opens, and the Google Antigravity app opens and shows version 2.x (Linux: `dpkg -s antigravity-app` shows `Version: 2.` or later), and the Claude desktop app opens (Linux: `dpkg -s claude-desktop` succeeds; Windows: `winget list --id Anthropic.Claude -e` lists it).

### Docker (optional)

Install Docker only to build and run a repo's container images on this machine. CI builds them otherwise, and nothing else in this guide needs it.

**Check first:** if `docker run --rm hello-world`, `docker buildx version` and `docker compose version` all succeed, skip this section.

#### Windows

Docker Desktop runs containers in WSL 2 and includes Buildx and Compose. It needs hardware virtualisation turned on in the BIOS/UEFI. It is free for personal use, education and small businesses; larger companies need a paid subscription ([Docker's terms](https://docs.docker.com/subscription/desktop-license/)).

**Ask the person** to run this in an administrator PowerShell, then restart the machine. If `wsl --status` already works, run `wsl --update` instead.

```powershell
wsl --install
```

Then:

```powershell
winget install --id Docker.DockerDesktop -e --source winget
```

**Ask the person** to start Docker Desktop, accept its terms and wait until it reports that the engine is running. Open a new terminal so that `docker` is on the `PATH`. If Docker Desktop was installed from a different administrator account, add the person's account to the `docker-users` group, then sign out and back in:

```powershell
net localgroup docker-users "$env:USERNAME" /add     # administrator PowerShell, with the person's user name
```

#### Linux (Ubuntu)

Ubuntu's own packages are enough:

```bash
sudo apt update && sudo apt install -y docker.io docker-buildx docker-compose-v2
sudo usermod -aG docker "$USER"
```

Then **ask the person to log out and back in**. The new group does not reach sessions that are already open, including Claude Code, T3 Code and VS Code, and until then `docker` fails with `permission denied while trying to connect to the docker API`.

Members of the `docker` group effectively have root access to the machine. To avoid that, skip `usermod` and run `docker` with `sudo`.

On Debian and other distributions, follow [Docker Engine for your distribution](https://docs.docker.com/engine/install/) instead, which also covers the Buildx and Compose plugins.

**Check:** `docker run --rm hello-world` prints `Hello from Docker!`, and `docker buildx version` and `docker compose version` both succeed.

## 3. CLI tools for GitHub workflows

The repos run their CI on GitHub Actions and are maintained through pull requests, so these command-line tools matter:

| Tool | Needed? | What it is for | Install |
|---|---|---|---|
| **gh** (GitHub CLI) | Required | Pull requests (`gh pr create`, `gh pr checks --watch`, `gh pr merge --squash`), Actions runs (`gh run list`, `gh run watch`, `gh run view --log-failed`, `gh workflow run` for manual-only workflows), and the GitHub side of `clone-repos`, `review-prs` and `repo-status --ci` | Step 2 |
| **uvx** (comes with uv) | Required | Runs Python CLIs on demand with nothing to install: `uvx pre-commit`, `uvx --from shellcheck-py shellcheck`, `uvx ruff` | Step 2 |
| **jq** | Optional | Filtering JSON from `gh ... --json`; gh's own `-q` covers most uses | Windows `winget install --id jqlang.jq -e`; Linux `sudo apt install -y jq` |
| **actionlint** | Optional | Lints `.github/workflows/*.yml` before pushing, catching mistakes that would otherwise only show up as a failed run | Windows `winget install --id rhysd.actionlint -e`; Linux: the release binary from [rhysd/actionlint](https://github.com/rhysd/actionlint/releases) |
| **Docker** | Optional | Only for building a repo's container images locally; CI builds them otherwise | [Step 2, Docker](#docker-optional) |

**gh token scopes.** gh's token needs `repo`, `read:org` and `workflow`. **Without `workflow`, GitHub rejects any push that changes a file in `.github/workflows/`**, which includes merging Dependabot's GitHub Actions updates locally. gh asks for `repo` and `read:org` by default but not `workflow`, so the login command in the next step adds it with `--scopes workflow`. To add it to an existing login:

```bash
gh auth refresh -h github.com -s workflow
```

**Check** (after step 4): `gh auth status` lists `repo`, `read:org` and `workflow`, and `gh run list -R koysor/repo-tools --limit 1` and `gh pr list -R koysor/repo-tools` both work.

## 4. Sign in to GitHub with an SSH key

One command signs in gh, creates an SSH key, uploads it to your GitHub account and tells gh to use SSH for git, so pushing never asks for a password.

**Check first:** if `gh auth status` already shows `Git operations protocol: ssh` and `ssh -T git@github.com` says "successfully authenticated", skip this step.

**Ask the person** whether they want a passphrase on the new SSH key. A passphrase protects the key if the machine is lost, at the cost of setting up the SSH agent below.

**Ask the person to run** (it opens a browser):

```bash
gh auth login --hostname github.com --git-protocol ssh --scopes workflow --web
```

When gh asks, choose **Generate a new SSH key** (or an existing key, if this machine has one) and **upload it to your GitHub account**. The key title can be the machine's name.

**Trust GitHub's host key** once, so git never stops to ask later. The sync scripts run git without a terminal, so a host-key question would make them fail instead of asking:

```bash
ssh -o StrictHostKeyChecking=accept-new -T git@github.com
```

It prints `Hi <username>! You've successfully authenticated, but GitHub does not provide shell access.` and exits with code 1; that is success. The fingerprint it records should match one of [GitHub's published SSH key fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints).

### Only if the key has a passphrase

Load it into the SSH agent once per login, so git does not ask for the passphrase on every push.

Windows (from an administrator PowerShell, once):

```powershell
Get-Service ssh-agent | Set-Service -StartupType Automatic
Start-Service ssh-agent
ssh-add $env:USERPROFILE\.ssh\id_ed25519
git config --global core.sshCommand "C:/Windows/System32/OpenSSH/ssh.exe"   # make git use the same agent
```

Linux: most desktops (GNOME, KDE) unlock the key with the login keyring. Otherwise run `eval "$(ssh-agent -s)" && ssh-add ~/.ssh/id_ed25519` at the start of a session.

**Check:** `gh auth status` shows `Git operations protocol: ssh` and the three scopes from step 3, and `ssh -T git@github.com` greets the right username.

## 5. Configure git

**Ask the person** which name and email to put on commits. Suggest GitHub's private noreply address, which keeps their real email out of public history. It is `<id>+<login>@users.noreply.github.com`, built from the two values these print:

```bash
gh api user -q .id
gh api user -q .login
```

Then:

```bash
git config --global user.name "<name>"
git config --global user.email "<email>"
git config --global init.defaultBranch main
git config --global pull.rebase true
```

Windows only, because some repos have deep folder paths:

```powershell
git config --global core.longpaths true
```

Leave `core.autocrlf` at the installer's default. A repo whose `.gitattributes` has `*.sh text eol=lf` keeps its shell scripts LF on Windows, as Git Bash needs. Not every repo has that rule yet; if a `.sh` script fails in Git Bash with `$'\r': command not found`, see [Troubleshooting](#troubleshooting).

**Check:** `git config --global user.name` and `git config --global user.email` print what the person chose.

## 6. Create the repos folder and clone repo-tools

The repos live side by side in one plain folder, which is not itself a git repo. The usual locations are `C:\Repos` on Windows and `~/repos` on Linux. Any folder works, because the tools find their sibling repos from wherever repo-tools is.

```powershell
# Windows
New-Item -ItemType Directory -Force C:\Repos | Out-Null
Set-Location C:\Repos
gh repo clone koysor/repo-tools
```

```bash
# Linux
mkdir -p ~/repos && cd ~/repos
gh repo clone koysor/repo-tools
```

**Check:** `git -C repo-tools remote get-url origin` starts with `git@github.com:`. If it starts with `https://`, gh is not set to SSH: run `gh config set git_protocol ssh`, then `git -C repo-tools remote set-url origin git@github.com:koysor/repo-tools.git`. This matters because the next step clones every other repo with the same protocol as repo-tools.

## 7. Clone every other repo

From the repos folder:

```bash
uv run --project repo-tools clone-repos --root . --yes
```

`clone-repos` lists the owner's repos with `gh repo list koysor` (archived repos and forks left out), clones each missing one next to repo-tools using SSH, and never touches a repo that is already there. GitHub only lists the private repos the signed-in account can see, so one command covers both cases: with access, everything is cloned; without it, the public repos are.

**Check:** `uv run --project repo-tools clone-repos --root . --check` says every repo is cloned.

## 8. Build every virtual environment

```bash
uv run --project repo-tools check-all --root .
```

For each repo with a `pyproject.toml`, this runs `uv sync --locked`, which creates `.venv` with the Python version the repo asks for and exactly the packages in `uv.lock`. Then it runs lint, format, type checks and tests, and prints one pass/fail table. A first run takes a few minutes while packages download.

On Windows each `.venv` gets a `Scripts\` folder of `.exe` launchers. If Windows Application Control blocks one (`os error 4551`), run the tool as a module instead: `uv run python -m pytest` rather than `uv run pytest`, or `uv run --project repo-tools python -m repo_tools.<module>`. `check-all` already does this for checks.

**Check:** every cell of the table says `pass` or `-` (a step that does not apply to that repo), and the exit code is 0.

## 9. Set up the Claude Code workspace

If the person has not signed in to Claude Code yet, **ask them to run** `claude` once and sign in. Also **ask the person** to launch **Claude** (from the Start menu on Windows, the application launcher on Linux, or `claude-desktop` in a terminal) and sign in to the desktop app.

**Ask the person** to open T3 Code and check that Claude is enabled and signed in under **Settings → Providers**.

If you copied `CLAUDE.private.md` from the old machine in step 1, put it in the repos folder first. Then, from the repos folder:

```bash
uv run --project repo-tools install-workspace --update
```

This writes the repos folder's `CLAUDE.md` (the shared guidance for working across the repos) and installs the `koysor-skills` Claude Code plugin at user scope. See [README.md](README.md#machine-setup-install_workspacepy) for details. Put back the Claude Code memory folder from step 1 too, if you copied it.

**Check:** `uv run --project repo-tools install-workspace --check` exits 0.

## 10. Per-repo extras

Some repos need one-time setup that only makes sense inside them. **Read the `README.md` and `CLAUDE.md` of every cloned repo** and carry out anything they list for a new clone. Typical examples:

- a one-time script or git setting that turns on the repo's own git hooks;
- a system tool the repo's scripts call, such as Docker;
- environment variables for running an app locally.

Then turn on pre-commit hooks in each repo that has a `.pre-commit-config.yaml`:

```bash
uvx pre-commit install
```

If pre-commit refuses because `core.hooksPath` is set, leave it: that repo runs its own hooks instead.

A repo's `launch_*.sh` scripts run directly on Linux. On Windows, run them from Git Bash (Claude Code's Bash tool), or use the `uv run ...` command inside them.

**Check:** each repo's one-time steps are done, and `git config --get core.hooksPath` or the presence of `.git/hooks/pre-commit` shows that hooks are enabled where the repo expects them.

## 11. Final check

Run these from the repos folder. Each one proves a different part of the setup:

| Command | Proves | Expect |
|---|---|---|
| `.\repo-tools\sync-check.cmd -Yes` (Windows) or `repo-tools/sync-check.sh --yes` (Linux) | Every repo cloned, fetched and up to date; workspace and plugin current | Every line `[ok]` |
| `uv run --project repo-tools check-conventions --root .` | Each repo follows the shared conventions | Exit 0 |
| `uv run --project repo-tools repo-status --root . --ci` | gh can read every repo's GitHub Actions results | All clean; CI passing |
| `uv run --project repo-tools review-prs --check --root .` | gh can read every repo's pull requests and checks | Runs without a "Needs attention" error (open PRs are fine) |
| `git -C repo-tools push --dry-run` | Pushing works over SSH without a password | `Everything up-to-date` |

Then report to the person in a short table: the tools and versions installed, how many repos were cloned, the `check-all` result, and anything skipped or left for them to do.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Permission denied (publickey)` | The SSH key is not on GitHub or not loaded. `gh ssh-key list` should show this machine's key; if not, `gh ssh-key add "$HOME/.ssh/id_ed25519.pub" --title "<machine>"`. With a passphrase, check `ssh-add -l` lists the key |
| `Host key verification failed` from a script | GitHub's host key is not trusted yet. Run the `ssh -o StrictHostKeyChecking=accept-new -T git@github.com` command from step 4 |
| A push touching `.github/workflows/` is rejected | The gh token lacks the `workflow` scope: `gh auth refresh -h github.com -s workflow` |
| Fewer repos cloned than expected | The signed-in account cannot see the others. That is expected for private repos without access. `gh auth status` shows which account is signed in |
| Port 22 is blocked (company or public Wi-Fi) | Use SSH over port 443. Add to `~/.ssh/config`: `Host github.com` / `Hostname ssh.github.com` / `Port 443` / `User git` (one per line) |
| An older clone still uses HTTPS | `git -C <repo> remote set-url origin git@github.com:koysor/<repo>.git` |
| `uv sync --locked` fails | `uv.lock` no longer matches `pyproject.toml`, usually because the clone is behind. Pull first (`sync-check`); if it still fails, the repo itself needs a fixed lock file |
| `os error 4551` on Windows | Application Control blocked a `.venv\Scripts\*.exe` launcher. Use `uv run python -m <tool>` |
| `uv` or `claude` not found right after installing | `PATH` is stale. Windows: the `$env:Path` line in step 2; Linux: open a new shell |
| `$'\r': command not found` when running a `.sh` script in Git Bash | The script was checked out with Windows line endings because the repo's `.gitattributes` has no `*.sh text eol=lf` rule. Add that rule to the repo's `.gitattributes` and commit it, then delete the script and run `git checkout -- <script>` to get it back with LF endings |
| `python3` runs an old Python | Expected: the system Python is not used. Always go through `uv run`, which uses the version each repo asks for |
